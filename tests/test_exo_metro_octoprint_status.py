from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from core.home_edge.anycubic_kobra import (
    BedThermistorEvidence,
    DeviceIdentity,
    EvidenceState,
    IdentityState,
    ThermistorHealth,
    evaluate_ntc_safety_gate,
)
from core.home_edge.octoprint_status import (
    PATH,
    SOURCE,
    OctoPrintStatusEndpoint,
    OctoPrintStatusProjection,
    PrinterStatusError,
)


NOW = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
IDENTITY = DeviceIdentity(
    state=IdentityState.VERIFIED,
    stable_hardware_key="usb:synthetic:only:test",
    reason="stable_usb_identity_observed",
)


class SyntheticProvider:
    def __init__(self, value: object) -> None:
        self.value = value
        self.reads = 0

    def read_status(self):
        self.reads += 1
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


def snapshot(**changes: object) -> dict[str, object]:
    value: dict[str, object] = {
        "source": SOURCE,
        "state": "printing",
        "checked_at": "2026-12-21T11:59:50Z",
        "progress_percent": 42.25,
        "remaining_seconds": 3661,
        "nozzle_actual_c": 201.4,
        "bed_actual_c": 59.8,
    }
    value.update(changes)
    return value


def projection(value: object) -> OctoPrintStatusProjection:
    return OctoPrintStatusProjection(
        SyntheticProvider(value), IDENTITY, clock=lambda: NOW
    )


@pytest.mark.parametrize("state", ["printing", "paused"])
def test_fresh_active_snapshot_is_bounded_and_contains_no_private_metadata(state: str) -> None:
    result = projection(snapshot(state=state)).read()

    assert result == {
        "schema": "skeleton.exo_metro.octoprint_status.v1",
        "source": SOURCE,
        "status": "active",
        "active_state": state,
        "visible": True,
        "checked_at": "2026-12-21T11:59:50Z",
        "progress_percent": 42.2,
        "remaining_seconds": 3661,
        "nozzle_actual_c": 201.4,
        "bed_actual_c": 59.8,
    }
    encoded = json.dumps(result).lower()
    assert all(term not in encoded for term in ("filename", "job_name", "api_key", "token", "credential"))


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"state": "idle"}, "idle"),
        ({"state": "operational"}, "idle"),
        ({"state": "disconnected"}, "offline"),
        ({"state": "offline"}, "offline"),
        ({"state": "error"}, "error"),
        ({"checked_at": "2026-12-21T11:58:00Z"}, "stale"),
        ({"checked_at": "invalid"}, "stale"),
        ({"progress_percent": 101}, "error"),
        ({"source": "browser_direct_octoprint"}, "error"),
        ({"filename": "private-model.gcode"}, "error"),
    ],
)
def test_non_active_stale_invalid_and_wrong_source_snapshots_hide(
    changes: dict[str, object], status: str
) -> None:
    result = projection(snapshot(**changes)).read()
    assert result["status"] == status
    assert result["visible"] is False
    assert result["progress_percent"] is None


def test_unknown_duration_and_bad_temperatures_do_not_invent_values() -> None:
    result = projection(
        snapshot(remaining_seconds=None, nozzle_actual_c="hot", bed_actual_c=999)
    ).read()
    assert result["visible"] is True
    assert result["remaining_seconds"] is None
    assert result["nozzle_actual_c"] is None
    assert result["bed_actual_c"] is None


def test_provider_failure_hides_and_unverified_identity_never_reads() -> None:
    assert projection(RuntimeError("private provider detail")).read()["status"] == "error"
    provider = SyntheticProvider(snapshot())
    with pytest.raises(PrinterStatusError, match="PRINTER_IDENTITY_NOT_VERIFIED"):
        OctoPrintStatusProjection(provider, DeviceIdentity(), clock=lambda: NOW)
    assert provider.reads == 0


def test_endpoint_is_session_gated_get_only_and_has_no_action_route() -> None:
    provider = SyntheticProvider(snapshot())
    status = OctoPrintStatusProjection(provider, IDENTITY, clock=lambda: NOW)
    endpoint = OctoPrintStatusEndpoint(status, lambda headers: headers.get("session") == "ok")

    denied = endpoint.handle("GET", PATH, {})
    assert denied.status == 401
    assert denied.body == {"error": "SESSION_REQUIRED"}
    assert provider.reads == 0
    assert endpoint.handle("POST", PATH, {"session": "ok"}).status == 404
    assert endpoint.handle("GET", PATH, {"session": "ok"}).status == 200
    assert endpoint.handle("GET", "/api/exo/metro/printer/start", {"session": "ok"}).status == 404


def test_ntc_gate_remains_closed_and_is_not_part_of_read_projection() -> None:
    decision = evaluate_ntc_safety_gate(
        BedThermistorEvidence(
            EvidenceState.APPLIED, ThermistorHealth.HEALTHY, NOW - timedelta(minutes=1)
        ),
        now=NOW,
    )
    assert not decision.autonomous_print_start_allowed
    assert not decision.unattended_print_start_allowed
    assert not decision.bed_leveling_allowed
    assert projection(snapshot()).read()["visible"] is True


def test_es5_renderer_hides_idle_without_layout_callback_and_renders_active() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is required for the ES5 renderer contract test")
    source = Path("web/exo-metro/printer-status.js")
    text = source.read_text(encoding="utf-8")
    assert all(token not in text for token in ("=>", "const ", "let ", "fetch("))
    script = r"""
var adapter = require('./web/exo-metro/printer-status.js');
function Node() { this.attrs = {hidden: 'hidden'}; this.style = {}; this.textContent = ''; }
Node.prototype.setAttribute = function (k, v) { this.attrs[k] = v; };
Node.prototype.removeAttribute = function (k) { delete this.attrs[k]; };
var ids = ['print-status','print-track','print-fill','print-percent','print-remaining','print-bed','print-nozzle'];
var map = {}, calls = 0, i;
for (i = 0; i < ids.length; i += 1) { map[ids[i]] = new Node(); }
var doc = {getElementById: function (id) { return map[id] || null; }};
var idle = {schema:'skeleton.exo_metro.octoprint_status.v1',source:'registered_home_edge_octoprint',status:'idle',visible:false};
if (adapter.render(doc, idle, function () { calls += 1; }) !== false) { process.exit(1); }
if (!map['print-status'].attrs.hidden || calls !== 0) { process.exit(2); }
var active = {schema:'skeleton.exo_metro.octoprint_status.v1',source:'registered_home_edge_octoprint',status:'active',active_state:'printing',visible:true,checked_at:'2026-12-21T11:59:50Z',progress_percent:42.2,remaining_seconds:null,nozzle_actual_c:null,bed_actual_c:60};
if (!adapter.render(doc, active, function () { calls += 1; })) { process.exit(3); }
if (map['print-status'].attrs.hidden || calls !== 1) { process.exit(4); }
if (map['print-fill'].style.width !== '42%' || map['print-remaining'].textContent !== '') { process.exit(5); }
if (map['print-nozzle'].textContent !== '—' || map['print-bed'].textContent !== '60 °C') { process.exit(6); }
"""
    subprocess.run([node, "-e", script], check=True, cwd=Path.cwd())
