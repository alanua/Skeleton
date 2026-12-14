"""Canonical least-privilege Home Assistant runtime for EXO Metro."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
import threading
import time
from typing import Any, Callable, Mapping, Protocol, Sequence

SCHEMA = "skeleton.exo_metro.ha_state.v2"
PUBLIC_ALIASES = ("desk", "tv_backlight", "lava", "television")
STABLE_DEVICE_IDS = {"desk": "metro-desk", "tv_backlight": "metro-tv-backlight",
                     "lava": "metro-lava", "television": "metro-television"}
LIGHT_ALIASES = frozenset(("desk", "tv_backlight", "lava"))
ALLOWED_ACTIONS = frozenset(("power", "brightness", "mode"))
_KEY = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


class MetroHAError(ValueError):
    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


class AuthenticatedHASession(Protocol):
    def get_state(self, entity_id: str) -> Mapping[str, Any]: ...


class RegisteredOperationDispatch(Protocol):
    def dispatch(self, operation_id: str, payload: Mapping[str, Any], *,
                 approval_ref: str, idempotency_key: str) -> Mapping[str, Any]: ...


class AuditSink(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...


@dataclass(frozen=True)
class MetroHABinding:
    alias: str
    stable_device_id: str
    entity_id: str | None = None
    entity_registry_id: str | None = None
    operations: Mapping[str, str] | None = None
    modes: Mapping[str, str] | None = None

    def __post_init__(self) -> None:
        if self.alias not in PUBLIC_ALIASES or STABLE_DEVICE_IDS[self.alias] != self.stable_device_id:
            raise MetroHAError("BINDING_STABLE_ID_MISMATCH")
        if (self.entity_id is None) != (self.entity_registry_id is None):
            raise MetroHAError("BINDING_EVIDENCE_INCOMPLETE")
        prefix = "light." if self.alias in LIGHT_ALIASES else "media_player."
        if self.entity_id is not None and not self.entity_id.startswith(prefix):
            raise MetroHAError("BINDING_DOMAIN_MISMATCH")
        if set(self.operations or ()) - ALLOWED_ACTIONS:
            raise MetroHAError("BINDING_OPERATION_NOT_ALLOWED")
        if self.modes and (self.alias not in LIGHT_ALIASES or "mode" not in (self.operations or {})):
            raise MetroHAError("BINDING_MODE_UNCONFIRMED")

    @property
    def enabled(self) -> bool:
        return self.entity_id is not None


@dataclass(frozen=True)
class MetroHARegistry:
    bindings: Mapping[str, MetroHABinding]

    def __post_init__(self) -> None:
        if set(self.bindings) != set(PUBLIC_ALIASES):
            raise MetroHAError("REGISTRY_ALIASES_INCOMPLETE")
        if any(value.alias != key for key, value in self.bindings.items()):
            raise MetroHAError("REGISTRY_ALIAS_MISMATCH")

    @classmethod
    def disabled(cls) -> "MetroHARegistry":
        return cls({a: MetroHABinding(a, STABLE_DEVICE_IDS[a]) for a in PUBLIC_ALIASES})


def resolve_runtime_registry(entity_registry_rows: Sequence[Mapping[str, Any]],
                             approved_bindings: Mapping[str, str], *,
                             operations: Mapping[str, Mapping[str, str]] | None = None,
                             modes: Mapping[str, Mapping[str, str]] | None = None) -> MetroHARegistry:
    """Resolve stable ids only from an approved HA entity-registry intake."""
    if set(approved_bindings) - set(STABLE_DEVICE_IDS.values()):
        raise MetroHAError("INTAKE_UNKNOWN_STABLE_DEVICE")
    rows: dict[str, Mapping[str, Any]] = {}
    for row in entity_registry_rows:
        key = row.get("id")
        if isinstance(key, str):
            if key in rows:
                raise MetroHAError("INTAKE_DUPLICATE_REGISTRY_ID")
            rows[key] = row
    result = {}
    for alias in PUBLIC_ALIASES:
        stable = STABLE_DEVICE_IDS[alias]
        registry_id = approved_bindings.get(stable)
        row = rows.get(registry_id) if registry_id else None
        entity_id = row.get("entity_id") if row else None
        prefix = "light." if alias in LIGHT_ALIASES else "media_player."
        enabled = (isinstance(entity_id, str) and row.get("disabled_by") is None
                   and row.get("hidden_by") is None
                   and isinstance(row.get("config_entry_id"), str) and bool(row["config_entry_id"])
                   and entity_id.startswith(prefix))
        result[alias] = MetroHABinding(
            alias, stable, entity_id if enabled else None, registry_id if enabled else None,
            (operations or {}).get(alias), (modes or {}).get(alias))
    return MetroHARegistry(result)


def _disabled(alias: str, error: str, configured: bool = False) -> dict[str, Any]:
    return {"alias": alias, "configured": configured, "available": False, "on": None,
            "brightness": None, "mode": None, "operations": [], "modes": [], "error": error}


def _normalize(binding: MetroHABinding, raw: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, Mapping) or not isinstance(raw.get("attributes", {}), Mapping):
        raise MetroHAError("STATE_MALFORMED")
    state, attrs = raw.get("state"), raw.get("attributes", {})
    if state in ("unavailable", "unknown", None):
        return _disabled(binding.alias, "STATE_UNAVAILABLE", True)
    if state not in ("on", "off"):
        raise MetroHAError("STATE_VALUE_NOT_ALLOWED")
    brightness = None
    if binding.alias in LIGHT_ALIASES and attrs.get("brightness") is not None:
        raw_brightness = attrs["brightness"]
        if isinstance(raw_brightness, bool) or not isinstance(raw_brightness, (int, float)) or not 0 <= raw_brightness <= 255:
            raise MetroHAError("STATE_BRIGHTNESS_INVALID")
        brightness = int(round(raw_brightness * 100.0 / 255.0))
    operations = [a for a in ("power", "brightness", "mode") if a in (binding.operations or {})]
    reverse_modes = {provider_value: label for label, provider_value in (binding.modes or {}).items()}
    selected_mode = reverse_modes.get(attrs.get("effect"))
    return {"alias": binding.alias, "configured": True, "available": True, "on": state == "on",
            "brightness": brightness, "mode": selected_mode, "operations": operations,
            "modes": sorted((binding.modes or {}).keys()), "error": None}


class MetroHAStateAdapter:
    def __init__(self, session: AuthenticatedHASession, registry: MetroHARegistry, *,
                 clock: Callable[[], float] = time.time) -> None:
        self._session, self.registry, self._clock = session, registry, clock

    def read_entity(self, alias: str) -> dict[str, Any]:
        if alias not in PUBLIC_ALIASES:
            raise MetroHAError("ALIAS_NOT_ALLOWED")
        binding = self.registry.bindings[alias]
        if not binding.enabled:
            return _disabled(alias, "BINDING_UNRESOLVED")
        try:
            return _normalize(binding, self._session.get_state(binding.entity_id or ""))
        except MetroHAError as exc:
            return _disabled(alias, exc.reason_code, True)
        except Exception:
            return _disabled(alias, "STATE_READ_FAILED", True)

    def read(self) -> dict[str, Any]:
        devices = [self.read_entity(alias) for alias in PUBLIC_ALIASES]
        return {"schema": SCHEMA, "status": "ok" if any(d["available"] for d in devices) else "degraded",
                "observed_at": int(self._clock()), "stale": False, "devices": devices}


class MetroHAMutationGate:
    """Serial typed operation with approval, idempotency, audit and fresh verify."""
    def __init__(self, adapter: MetroHAStateAdapter, dispatcher: RegisteredOperationDispatch,
                 audit: AuditSink) -> None:
        self.adapter, self.dispatcher, self.audit = adapter, dispatcher, audit
        self._lock, self._receipts = threading.Lock(), {}

    def mutate(self, alias: str, action: str, value: object, *, approval_ref: str,
               idempotency_key: str) -> Mapping[str, Any]:
        if alias not in PUBLIC_ALIASES or action not in ALLOWED_ACTIONS:
            raise MetroHAError("OPERATION_NOT_ALLOWED")
        if not isinstance(approval_ref, str) or not _KEY.fullmatch(approval_ref):
            raise MetroHAError("APPROVAL_REQUIRED")
        if not isinstance(idempotency_key, str) or not _KEY.fullmatch(idempotency_key):
            raise MetroHAError("IDEMPOTENCY_KEY_INVALID")
        binding = self.adapter.registry.bindings[alias]
        operation_id = (binding.operations or {}).get(action)
        if not binding.enabled or not operation_id:
            raise MetroHAError("OPERATION_DISABLED")
        if action == "power" and not isinstance(value, bool):
            raise MetroHAError("POWER_VALUE_INVALID")
        if action == "brightness" and (isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100):
            raise MetroHAError("BRIGHTNESS_VALUE_INVALID")
        if action == "mode" and (not isinstance(value, str) or value not in (binding.modes or {})):
            raise MetroHAError("MODE_NOT_CONFIRMED")
        fingerprint = (alias, action, json.dumps(value, sort_keys=True))
        with self._lock:
            prior = self._receipts.get(idempotency_key)
            if prior:
                if prior[0] != fingerprint:
                    raise MetroHAError("IDEMPOTENCY_CONFLICT")
                return prior[1]
            if not self.adapter.read_entity(alias)["available"]:
                raise MetroHAError("FRESH_PRECONDITION_REQUIRED")
            payload = {"entity_id": binding.entity_id,
                       "value": (binding.modes or {}).get(value, value)}
            try:
                receipt = self.dispatcher.dispatch(operation_id, payload,
                    approval_ref=approval_ref, idempotency_key=idempotency_key)
                after = self.adapter.read_entity(alias)
                matches = ((action == "power" and after.get("on") is value)
                           or (action == "brightness" and after.get("brightness") == value)
                           or (action == "mode" and after.get("mode") == value))
                if not after["available"] or not matches:
                    raise MetroHAError("POSTCONDITION_NOT_VERIFIED")
                public = {"status": "verified", "alias": alias, "action": action,
                          "state": after, "dispatch_status": receipt.get("status", "accepted")}
                self._receipts[idempotency_key] = (fingerprint, public)
                self._audit(alias, action, idempotency_key, "verified", None)
                return public
            except Exception as exc:
                reason = exc.reason_code if isinstance(exc, MetroHAError) else "DISPATCH_FAILED"
                self._audit(alias, action, idempotency_key, "failed", reason)
                raise MetroHAError(reason) from exc

    def _audit(self, alias: str, action: str, key: str, outcome: str, reason: str | None) -> None:
        event = {"event_type": "exo_metro_ha_operation", "device": STABLE_DEVICE_IDS[alias],
                 "action": action, "outcome": outcome, "idempotency_ref": key}
        if reason: event["reason"] = reason
        self.audit.append(event)


@dataclass(frozen=True)
class MetroHTTPResponse:
    status: int
    body: Mapping[str, Any]
    headers: Mapping[str, str]


class MetroHAEndpoint:
    """Same-origin authenticated endpoint mounted by the canonical Metro server."""
    def __init__(self, adapter: MetroHAStateAdapter, gate: MetroHAMutationGate,
                 session_verifier: Callable[[Mapping[str, str]], bool],
                 csrf_verifier: Callable[[Mapping[str, str]], bool],
                 approval_verifier: Callable[[object], str | None]) -> None:
        self.adapter, self.gate = adapter, gate
        self.session_verifier, self.csrf_verifier = session_verifier, csrf_verifier
        self.approval_verifier = approval_verifier

    def handle(self, method: str, path: str, headers: Mapping[str, str],
               raw_body: bytes = b"") -> MetroHTTPResponse:
        common = {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store",
                  "X-Content-Type-Options": "nosniff"}
        if not self.session_verifier(headers):
            return MetroHTTPResponse(401, {"error": "SESSION_REQUIRED"}, common)
        if method == "GET" and path == "/api/exo/metro/ha/state":
            return MetroHTTPResponse(200, self.adapter.read(), common)
        if method != "POST" or path != "/api/exo/metro/ha/operations":
            return MetroHTTPResponse(404, {"error": "NOT_FOUND"}, common)
        if not self.csrf_verifier(headers):
            return MetroHTTPResponse(403, {"error": "CSRF_INVALID"}, common)
        try:
            if len(raw_body) > 2048: raise MetroHAError("REQUEST_TOO_LARGE")
            data = json.loads(raw_body.decode("utf-8"))
            required = {"alias", "action", "value", "approval", "idempotency_key"}
            if not isinstance(data, dict) or set(data) != required:
                raise MetroHAError("REQUEST_SHAPE_INVALID")
            approval = self.approval_verifier(data["approval"])
            if not approval: raise MetroHAError("APPROVAL_REQUIRED")
            result = self.gate.mutate(data["alias"], data["action"], data["value"],
                approval_ref=approval, idempotency_key=data["idempotency_key"])
            return MetroHTTPResponse(200, result, common)
        except (UnicodeError, json.JSONDecodeError):
            return MetroHTTPResponse(400, {"error": "REQUEST_JSON_INVALID"}, common)
        except MetroHAError as exc:
            status = 409 if exc.reason_code.startswith(("POSTCONDITION", "IDEMPOTENCY")) else 422
            return MetroHTTPResponse(status, {"error": exc.reason_code}, common)
