"""Bounded read-only OctoPrint telemetry projection for the EXO Metro panel.

This module is deliberately transport-free.  A separately approved runtime
adapter must obtain a snapshot through the registered Home Edge/OctoPrint
path and keep credentials server-side.  This code only validates and
normalizes that snapshot for a session-gated same-origin endpoint.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Any, Callable, Final, Mapping, Protocol

from .anycubic_kobra import DeviceIdentity, IdentityState


SCHEMA: Final = "skeleton.exo_metro.octoprint_status.v1"
SOURCE: Final = "registered_home_edge_octoprint"
PATH: Final = "/api/exo/metro/printer/status"
DEFAULT_MAX_AGE: Final = timedelta(seconds=45)
MAX_FUTURE_SKEW: Final = timedelta(seconds=5)
MAX_REMAINING_SECONDS: Final = 7 * 24 * 60 * 60
_ACTIVE_STATES: Final = frozenset(("printing", "paused"))
_IDLE_STATES: Final = frozenset(("idle", "operational"))
_OFFLINE_STATES: Final = frozenset(("offline", "disconnected"))


class PrinterStatusError(ValueError):
    """The provider or endpoint input failed the public-safe contract."""


class RegisteredOctoPrintReadAdapter(Protocol):
    """Existing server-local provider boundary; it must not expose secrets."""

    def read_status(self) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class PrinterStatusResponse:
    status: int
    body: Mapping[str, Any]
    headers: Mapping[str, str]


def _iso8601(value: object) -> datetime | None:
    if not isinstance(value, str) or not value or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _number(value: object, minimum: float, maximum: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    if not math.isfinite(result) or result < minimum or result > maximum:
        return None
    return result


def _hidden(status: str, checked_at: str | None = None) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "source": SOURCE,
        "status": status,
        "visible": False,
        "checked_at": checked_at,
        "progress_percent": None,
        "remaining_seconds": None,
        "nozzle_actual_c": None,
        "bed_actual_c": None,
    }


class OctoPrintStatusProjection:
    """Normalize one verified Kobra snapshot without adding a second executor."""

    def __init__(
        self,
        provider: RegisteredOctoPrintReadAdapter,
        identity: DeviceIdentity,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        max_age: timedelta = DEFAULT_MAX_AGE,
    ) -> None:
        if identity.state is not IdentityState.VERIFIED or not identity.stable_hardware_key:
            raise PrinterStatusError("PRINTER_IDENTITY_NOT_VERIFIED")
        if max_age <= timedelta(0) or max_age > timedelta(minutes=5):
            raise PrinterStatusError("MAX_AGE_OUT_OF_BOUNDS")
        self._provider = provider
        self._clock = clock
        self._max_age = max_age

    def read(self) -> dict[str, Any]:
        try:
            raw = self._provider.read_status()
        except Exception:
            return _hidden("error")
        if not isinstance(raw, Mapping) or set(raw) - {
            "source", "state", "checked_at", "progress_percent",
            "remaining_seconds", "nozzle_actual_c", "bed_actual_c",
        }:
            return _hidden("error")
        if raw.get("source") != SOURCE:
            return _hidden("error")
        observed = _iso8601(raw.get("checked_at"))
        checked_at = observed.isoformat().replace("+00:00", "Z") if observed else None
        now = self._clock()
        if now.tzinfo is None:
            raise PrinterStatusError("CLOCK_MUST_BE_TIMEZONE_AWARE")
        if observed is None or now - observed > self._max_age or observed - now > MAX_FUTURE_SKEW:
            return _hidden("stale", checked_at)
        state = raw.get("state")
        if state in _OFFLINE_STATES:
            return _hidden("offline", checked_at)
        if state in _IDLE_STATES:
            return _hidden("idle", checked_at)
        if state == "error":
            return _hidden("error", checked_at)
        if state not in _ACTIVE_STATES:
            return _hidden("error", checked_at)

        progress = _number(raw.get("progress_percent"), 0, 100)
        if progress is None:
            return _hidden("error", checked_at)
        remaining_raw = raw.get("remaining_seconds")
        remaining = None if remaining_raw is None else _number(
            remaining_raw, 0, MAX_REMAINING_SECONDS
        )
        if remaining_raw is not None and remaining is None:
            return _hidden("error", checked_at)
        return {
            "schema": SCHEMA,
            "source": SOURCE,
            "status": "active",
            "active_state": state,
            "visible": True,
            "checked_at": checked_at,
            "progress_percent": round(progress, 1),
            "remaining_seconds": None if remaining is None else int(remaining),
            "nozzle_actual_c": _number(raw.get("nozzle_actual_c"), -20, 500),
            "bed_actual_c": _number(raw.get("bed_actual_c"), -20, 200),
        }


class OctoPrintStatusEndpoint:
    """Session-gated GET-only endpoint contract for the canonical Metro server."""

    def __init__(
        self,
        projection: OctoPrintStatusProjection,
        session_verifier: Callable[[Mapping[str, str]], bool],
    ) -> None:
        self._projection = projection
        self._session_verifier = session_verifier

    def handle(
        self, method: str, path: str, headers: Mapping[str, str]
    ) -> PrinterStatusResponse:
        common = {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        }
        if not self._session_verifier(headers):
            return PrinterStatusResponse(401, {"error": "SESSION_REQUIRED"}, common)
        if method != "GET" or path != PATH:
            return PrinterStatusResponse(404, {"error": "NOT_FOUND"}, common)
        return PrinterStatusResponse(200, self._projection.read(), common)
