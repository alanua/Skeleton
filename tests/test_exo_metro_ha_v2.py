from __future__ import annotations
import json
from pathlib import Path
import subprocess
import pytest
from core.exo_metro_ha import (MetroHAEndpoint, MetroHAError, MetroHAMutationGate,
    MetroHAStateAdapter, resolve_runtime_registry)

ROWS = [
 {"id":"r1","entity_id":"light.one","config_entry_id":"c","disabled_by":None,"hidden_by":None},
 {"id":"r2","entity_id":"light.two","config_entry_id":"c","disabled_by":None,"hidden_by":None},
 {"id":"r3","entity_id":"light.three","config_entry_id":"c","disabled_by":"user","hidden_by":None},
 {"id":"r4","entity_id":"media_player.four","config_entry_id":"c","disabled_by":None,"hidden_by":None}]
APPROVED={"metro-desk":"r1","metro-tv-backlight":"r2","metro-lava":"missing","metro-television":"r4"}
OPS={"desk":{"power":"ha.metro.set_power","brightness":"ha.metro.set_brightness"},
     "television":{"power":"ha.metro.set_power"}}

class Session:
 def __init__(self):
  self.states={"light.one":{"state":"on","attributes":{"brightness":128,"access_token":"private"}},
   "light.two":{"state":"unknown","attributes":{}},"media_player.four":{"state":"on","attributes":{}}}
  self.calls=[]
 def get_state(self, entity_id):
  self.calls.append(entity_id); return self.states[entity_id]

class Dispatch:
 def __init__(self, session): self.session,self.calls=session,[]
 def dispatch(self, operation_id, payload, *, approval_ref, idempotency_key):
  self.calls.append((operation_id,dict(payload),approval_ref,idempotency_key))
  target=self.session.states[payload["entity_id"]]
  if operation_id.endswith("set_power"): target["state"]="on" if payload["value"] else "off"
  else: target["attributes"]["brightness"]=round(payload["value"]*255/100)
  return {"status":"accepted"}

class Audit:
 def __init__(self): self.events=[]
 def append(self,event): self.events.append(event)

def build():
 registry=resolve_runtime_registry(ROWS,APPROVED,operations=OPS)
 session=Session(); adapter=MetroHAStateAdapter(session,registry,clock=lambda:100); audit=Audit()
 return registry,session,adapter,audit,MetroHAMutationGate(adapter,Dispatch(session),audit)

def test_intake_resolves_exact_ids_and_unknown_bindings_stay_disabled():
 registry,_,adapter,_,_=build()
 assert registry.bindings["desk"].entity_id=="light.one"
 assert not registry.bindings["lava"].enabled
 result=adapter.read(); devices={row["alias"]:row for row in result["devices"]}
 assert devices["lava"]["error"]=="BINDING_UNRESOLVED"
 assert devices["tv_backlight"]["error"]=="STATE_UNAVAILABLE"
 assert devices["desk"]["brightness"]==50
 assert "private" not in repr(result)

def test_typed_approved_idempotent_audited_independently_verified_mutation():
 _,session,_,audit,gate=build()
 result=gate.mutate("desk","power",False,approval_ref="approval-123",idempotency_key="request-123")
 replay=gate.mutate("desk","power",False,approval_ref="approval-123",idempotency_key="request-123")
 assert result==replay and result["status"]=="verified"
 assert session.calls==["light.one","light.one"]
 assert audit.events[0]["outcome"]=="verified"
 with pytest.raises(MetroHAError,match="IDEMPOTENCY_CONFLICT"):
  gate.mutate("desk","power",True,approval_ref="approval-123",idempotency_key="request-123")

def test_unbound_unconfirmed_and_unapproved_operations_fail_closed():
 _,_,_,_,gate=build()
 with pytest.raises(MetroHAError,match="OPERATION_DISABLED"):
  gate.mutate("lava","power",False,approval_ref="approval-123",idempotency_key="request-456")
 with pytest.raises(MetroHAError,match="OPERATION_DISABLED"):
  gate.mutate("desk","mode","Лава",approval_ref="approval-123",idempotency_key="request-789")
 with pytest.raises(MetroHAError,match="APPROVAL_REQUIRED"):
  gate.mutate("desk","power",False,approval_ref="",idempotency_key="request-999")

def test_endpoint_requires_session_csrf_exact_shape_and_server_approval():
 _,_,adapter,_,gate=build()
 endpoint=MetroHAEndpoint(adapter,gate,
  session_verifier=lambda h:h.get("Cookie")=="session=valid",
  csrf_verifier=lambda h:h.get("X-CSRF-Token")=="csrf-valid",
  approval_verifier=lambda v:"approval-123" if v=="one-shot" else None)
 assert endpoint.handle("GET","/api/exo/metro/ha/state",{}).status==401
 headers={"Cookie":"session=valid","X-CSRF-Token":"bad"}
 assert endpoint.handle("POST","/api/exo/metro/ha/operations",headers,b"{}").status==403
 headers["X-CSRF-Token"]="csrf-valid"
 body=json.dumps({"alias":"desk","action":"power","value":False,"approval":"one-shot",
                  "idempotency_key":"request-abc"}).encode()
 response=endpoint.handle("POST","/api/exo/metro/ha/operations",headers,body)
 assert response.status==200 and response.body["status"]=="verified"
 assert response.headers["Cache-Control"]=="no-store"

def test_browser_is_safari9_es5_same_origin_bounded_and_non_optimistic():
 root=Path(__file__).resolve().parents[1]
 script=(root/"web/exo-metro/ha-controls.js").read_text(encoding="utf-8")
 subprocess.run(["node","--check",str(root/"web/exo-metro/ha-controls.js")],check=True)
 for token in ("const ","let ","=>","fetch(","Promise",'type="module"'): assert token not in script
 assert "/api/exo/metro/ha/state" in script and "/api/exo/metro/ha/operations" in script
 assert "X-CSRF-Token" in script and "withCredentials = true" in script
 assert "setTimeout(function () { input.onchange(); }, 400)" in script
 assert 'response.status === "verified"' in script
 assert "powerOffSerial" in script and "var MODES" not in script
