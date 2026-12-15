"""Guarded EXO Metro transport facade for the canonical Home Edge TV endpoint.

The host web service owns authentication and its existing cookie.  This module
adds no listener or executor: it calls the already-signed Media gateway through
``MediaGateway`` and exposes sanitized values suitable for a same-origin UI.
"""

from __future__ import annotations

import base64
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import hmac
import json
import math
import re
import time
from typing import Any, Callable, Mapping, Protocol


TV_STATUS_PATH = "/api/media/endpoints/home_edge_tv/status"
TV_REMOTE_STATUS_PATH = "/api/media/endpoints/home_edge_tv/remote/status"
TV_REMOTE_CONTROL_PATH = "/api/media/endpoints/home_edge_tv/remote/control"
TV_SEEK_PATH = "/api/media/endpoints/home_edge_tv/seek"
EXO_TV_STATE_PATH = "/api/exo/metro/tv/state"
EXO_TV_OPERATIONS_PATH = "/api/exo/metro/tv/operations"
ALLOWED_ACTIONS = frozenset({"playpause", "back", "forward", "seek"})
MAX_SEEK_SECONDS = 7 * 24 * 60 * 60
CONTEXT_MAX_AGE_SECONDS = 15
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}$")


class MediaGateway(Protocol):
    """Existing authenticated/signed gateway; implementations retain signing."""

    def get(self, path: str) -> Mapping[str, Any]: ...
    def post(self, path: str, body: Mapping[str, Any]) -> Mapping[str, Any]: ...


class TvControlError(ValueError):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class PanelAuthority:
    authenticated: bool
    operator_approved: bool
    csrf_token: str
    expected_origin: str
    session_binding: str


@dataclass(frozen=True)
class _Snapshot:
    available: bool
    paused: bool | None
    position: float | None
    duration: float | None
    seekable: bool
    identity: str | None
    mode: str | None


class ExoMetroTvController:
    """Fail-closed transport facade scoped to one active TV video session."""

    def __init__(
        self,
        gateway: MediaGateway,
        context_key: bytes,
        *,
        clock: Callable[[], float] = time.time,
        audit: Callable[[Mapping[str, Any]], None] | None = None,
        idempotency_limit: int = 256,
    ) -> None:
        if len(context_key) < 32:
            raise ValueError("context_key_too_short")
        self.gateway = gateway
        self._key = context_key
        self._clock = clock
        self._audit = audit or (lambda event: None)
        self._seen: OrderedDict[str, Mapping[str, Any]] = OrderedDict()
        self._idempotency_limit = idempotency_limit

    def state(self, authority: PanelAuthority) -> dict[str, Any]:
        self._require_auth(authority)
        snapshot = self._read_snapshot()
        now = self._clock()
        result = self._public_state(snapshot, now, authority)
        self._audit_event("state", "allowed", snapshot)
        return result

    def operate(
        self,
        authority: PanelAuthority,
        *,
        origin: str,
        csrf: str,
        body: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_auth(authority)
        if not authority.operator_approved:
            raise TvControlError(403, "operator_approval_required")
        if not origin or not hmac.compare_digest(origin, authority.expected_origin):
            raise TvControlError(403, "same_origin_required")
        if not csrf or not hmac.compare_digest(csrf, authority.csrf_token):
            raise TvControlError(403, "csrf_invalid")
        action, request_id, supplied_context, position = self._validate_operation(body)

        cached = self._seen.get(request_id)
        if cached is not None:
            self._audit_event(action, "duplicate", None, request_id=request_id)
            return dict(cached)

        before = self._read_snapshot()
        if not before.available or before.identity is None:
            raise TvControlError(409, "compatible_tv_video_not_active")
        context = self._decode_context(supplied_context)
        if context["expires_at"] < self._clock():
            raise TvControlError(409, "media_context_stale")
        if context.get("session") != authority.session_binding:
            raise TvControlError(409, "panel_session_changed")
        if context["identity"] != before.identity or context["mode"] != before.mode:
            raise TvControlError(409, "media_context_changed")

        if action == "seek":
            assert position is not None
            if not before.seekable or before.duration is None:
                raise TvControlError(409, "seek_not_available")
            if position > before.duration:
                raise TvControlError(422, "position_out_of_range")
            self.gateway.post(TV_SEEK_PATH, {"position": position})
        else:
            self.gateway.post(TV_REMOTE_CONTROL_PATH, {"action": action, "phase": "tap"})

        # This is deliberately a separate signed read, never the mutation reply.
        after = self._read_snapshot()
        if after.identity != before.identity or after.mode != before.mode or not after.available:
            self._audit_event(action, "postcondition_failed", after, request_id=request_id)
            raise TvControlError(409, "independent_postcondition_failed")
        if action == "seek" and (after.position is None or abs(after.position - position) > 2.0):
            self._audit_event(action, "postcondition_failed", after, request_id=request_id)
            raise TvControlError(409, "independent_postcondition_failed")
        if action == "playpause" and after.paused == before.paused:
            self._audit_event(action, "postcondition_failed", after, request_id=request_id)
            raise TvControlError(409, "independent_postcondition_failed")
        if action == "back" and (before.position is None or after.position is None or after.position >= before.position):
            self._audit_event(action, "postcondition_failed", after, request_id=request_id)
            raise TvControlError(409, "independent_postcondition_failed")
        if action == "forward" and (before.position is None or after.position is None or after.position <= before.position):
            self._audit_event(action, "postcondition_failed", after, request_id=request_id)
            raise TvControlError(409, "independent_postcondition_failed")

        result = self._public_state(after, self._clock(), authority)
        result["request_id"] = request_id
        self._remember(request_id, result)
        self._audit_event(action, "confirmed", after, request_id=request_id)
        return result

    def _read_snapshot(self) -> _Snapshot:
        status = self.gateway.get(TV_STATUS_PATH)
        remote = self.gateway.get(TV_REMOTE_STATUS_PATH)
        endpoint = str(status.get("endpoint_id", "home_edge_tv"))
        mode = _text(status.get("mode"))
        media_type = _text(remote.get("media_type") or status.get("media_type"))
        active = bool(remote.get("active", status.get("active", False)))
        is_live = bool(remote.get("is_live", False))
        duration = _finite_nonnegative(remote.get("duration_seconds"))
        position = _finite_nonnegative(remote.get("position_seconds"))
        playing = remote.get("playing")
        paused = None if not isinstance(playing, bool) else not playing
        identity_parts = [
            _text(status.get("job_id") or remote.get("job_id")),
            _text(status.get("source_id") or remote.get("source_id")),
            _text(remote.get("video_id") or status.get("video_id")),
        ]
        identity_raw = "\x1f".join(part or "" for part in identity_parts)
        compatible_mode = mode in {"mpv", "video"}
        compatible_type = media_type in {None, "video", "movie", "episode"}
        available = endpoint == "home_edge_tv" and active and compatible_mode and compatible_type and any(identity_parts)
        identity = hashlib.sha256(identity_raw.encode("utf-8")).hexdigest() if available else None
        seekable = bool(available and not is_live and duration is not None and duration > 0 and remote.get("is_seekable", True))
        return _Snapshot(available, paused if available else None, position if available else None,
                         duration if available else None, seekable, identity, mode if available else None)

    def _public_state(self, snapshot: _Snapshot, now: float, authority: PanelAuthority) -> dict[str, Any]:
        checked_at = datetime.fromtimestamp(now, UTC).isoformat().replace("+00:00", "Z")
        context = self._encode_context(snapshot, now, authority.session_binding) if snapshot.available else None
        return {
            "available": snapshot.available,
            "paused": snapshot.paused,
            "position_seconds": snapshot.position,
            "duration_seconds": snapshot.duration,
            "seekable": snapshot.seekable,
            "media_context": context,
            "checked_at": checked_at,
            "csrf": authority.csrf_token,
        }

    def _encode_context(self, snapshot: _Snapshot, now: float, session_binding: str) -> str:
        payload = json.dumps({"identity": snapshot.identity, "mode": snapshot.mode,
                              "session": session_binding,
                              "expires_at": int(now + CONTEXT_MAX_AGE_SECONDS)},
                             sort_keys=True, separators=(",", ":")).encode()
        signature = hmac.new(self._key, payload, hashlib.sha256).digest()
        return _b64(payload) + "." + _b64(signature)

    def _decode_context(self, value: str) -> Mapping[str, Any]:
        try:
            payload_text, signature_text = value.split(".", 1)
            payload = _unb64(payload_text)
            signature = _unb64(signature_text)
            expected = hmac.new(self._key, payload, hashlib.sha256).digest()
            decoded = json.loads(payload)
        except (ValueError, TypeError, json.JSONDecodeError):
            raise TvControlError(422, "media_context_invalid") from None
        if not hmac.compare_digest(signature, expected) or not isinstance(decoded, dict):
            raise TvControlError(422, "media_context_invalid")
        if not isinstance(decoded.get("expires_at"), int) or not isinstance(decoded.get("identity"), str):
            raise TvControlError(422, "media_context_invalid")
        return decoded

    def _validate_operation(self, body: Mapping[str, Any]) -> tuple[str, str, str, float | None]:
        if not isinstance(body, Mapping) or set(body) - {"action", "position_seconds", "request_id", "media_context"}:
            raise TvControlError(422, "operation_invalid")
        action = body.get("action")
        request_id = body.get("request_id")
        context = body.get("media_context")
        if action not in ALLOWED_ACTIONS or not isinstance(request_id, str) or not REQUEST_ID_RE.fullmatch(request_id):
            raise TvControlError(422, "operation_invalid")
        if not isinstance(context, str) or len(context) > 1024:
            raise TvControlError(422, "operation_invalid")
        position = None
        if action == "seek":
            position = _finite_nonnegative(body.get("position_seconds"))
            if position is None or position > MAX_SEEK_SECONDS:
                raise TvControlError(422, "position_out_of_range")
        elif "position_seconds" in body:
            raise TvControlError(422, "operation_invalid")
        return action, request_id, context, position

    def _require_auth(self, authority: PanelAuthority) -> None:
        if not authority.authenticated:
            raise TvControlError(401, "authentication_required")

    def _remember(self, key: str, value: Mapping[str, Any]) -> None:
        self._seen[key] = dict(value)
        self._seen.move_to_end(key)
        while len(self._seen) > self._idempotency_limit:
            self._seen.popitem(last=False)

    def _audit_event(self, action: str, outcome: str, snapshot: _Snapshot | None, *, request_id: str | None = None) -> None:
        self._audit({"schema": "skeleton.exo.metro.tv_audit.v1", "action": action,
                     "outcome": outcome, "request_id": request_id,
                     "endpoint_id": "home_edge_tv", "media_context": snapshot.identity if snapshot else None,
                     "at": datetime.fromtimestamp(self._clock(), UTC).isoformat().replace("+00:00", "Z")})


def _finite_nonnegative(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) and result >= 0 else None


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= 256 else None


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
