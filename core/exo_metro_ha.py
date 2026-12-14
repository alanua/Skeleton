"""Least-privilege Home Assistant read model for the EXO Metro display.

Private entity ids are supplied at runtime and never enter the public response.
The initial contract is intentionally read-only.  A future mutation path must
use registered Skeleton operations rather than accepting HA service names.
"""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Callable, Mapping, Protocol


SCHEMA = "skeleton.exo_metro.ha_state.v1"
PUBLIC_ALIASES = ("desk", "tv_backlight", "lava", "television")
LIGHT_ALIASES = frozenset(("desk", "tv_backlight", "lava"))


class MetroHAError(ValueError):
    """The HA response or requested operation violated the display contract."""


class AuthenticatedHASession(Protocol):
    """Existing authenticated server-side display session (token stays here)."""

    def get_state(self, entity_id: str) -> Mapping[str, Any]: ...


class RegisteredOperationDispatch(Protocol):
    def dispatch(
        self, operation_id: str, payload: Mapping[str, Any], *,
        approval_ref: str, idempotency_key: str,
    ) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class MetroHARegistry:
    """Runtime-only binding of public aliases to private HA ids."""

    entity_ids: Mapping[str, str]
    operation_ids: Mapping[str, Mapping[str, str]] | None = None

    def __post_init__(self) -> None:
        if set(self.entity_ids) != set(PUBLIC_ALIASES):
            raise MetroHAError("exactly the confirmed Metro aliases are required")
        if any(not isinstance(value, str) or not value.strip() for value in self.entity_ids.values()):
            raise MetroHAError("every alias requires a private runtime entity id")
        unknown = set(self.operation_ids or ()) - set(PUBLIC_ALIASES)
        if unknown:
            raise MetroHAError("operation registry contains a non-allowlisted alias")


def _brightness(attributes: Mapping[str, Any], is_light: bool) -> int | None:
    if not is_light:
        return None
    raw = attributes.get("brightness")
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw < 0 or raw > 255:
        raise MetroHAError("invalid brightness")
    return int(round(raw * 100.0 / 255.0))


def _normalize(alias: str, raw: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise MetroHAError("state must be an object")
    state = raw.get("state")
    attributes = raw.get("attributes", {})
    if not isinstance(attributes, Mapping):
        raise MetroHAError("attributes must be an object")
    available = state not in ("unavailable", "unknown", None)
    if available and state not in ("on", "off"):
        raise MetroHAError("state is not an allowlisted on/off value")
    return {
        "alias": alias,
        "available": available,
        "on": state == "on" if available else None,
        "brightness": _brightness(attributes, alias in LIGHT_ALIASES) if available else None,
    }


class MetroHAStateAdapter:
    """Projects confirmed devices from an authenticated HA session."""

    def __init__(
        self, session: AuthenticatedHASession, registry: MetroHARegistry, *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._session = session
        self._registry = registry
        self._clock = clock
        self._last_good: dict[str, Any] | None = None

    def read(self) -> dict[str, Any]:
        now = int(self._clock())
        try:
            devices = [_normalize(alias, self._session.get_state(self._registry.entity_ids[alias])) for alias in PUBLIC_ALIASES]
        except Exception as exc:
            if self._last_good is None:
                return {"schema": SCHEMA, "status": "error", "observed_at": now, "stale": False,
                        "mutations_enabled": False, "devices": [], "error": "state_unavailable"}
            cached = dict(self._last_good)
            cached["status"] = "stale"
            cached["stale"] = True
            cached["mutations_enabled"] = False
            cached["error"] = "state_refresh_failed"
            return cached
        result = {"schema": SCHEMA, "status": "ok", "observed_at": now, "stale": False,
                  "mutations_enabled": False, "devices": devices}
        self._last_good = result
        return dict(result)


class MetroHAMutationGate:
    """Fail-closed future write gate; no raw HA service dispatch is accepted."""

    def __init__(
        self, adapter: MetroHAStateAdapter, registry: MetroHARegistry,
        dispatcher: RegisteredOperationDispatch | None = None,
    ) -> None:
        self._adapter = adapter
        self._registry = registry
        self._dispatcher = dispatcher

    def mutate(
        self, alias: str, action: str, value: int | bool | str | None, *,
        approval_ref: str | None, idempotency_key: str | None,
    ) -> Mapping[str, Any]:
        if alias not in PUBLIC_ALIASES or action not in ("power", "brightness", "mode"):
            raise MetroHAError("device action is not allowlisted")
        if not approval_ref:
            raise MetroHAError("explicit operator approval is required")
        if not idempotency_key:
            raise MetroHAError("idempotency key is required")
        operation_id = (self._registry.operation_ids or {}).get(alias, {}).get(action)
        if not operation_id or self._dispatcher is None:
            raise MetroHAError("registered per-device operation is required")
        if action == "power" and not isinstance(value, bool):
            raise MetroHAError("power must be boolean")
        if action == "brightness" and (
            isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > 100
        ):
            raise MetroHAError("brightness must be an integer from 1 to 100")
        before = self._adapter.read()
        if before["status"] != "ok":
            raise MetroHAError("fresh pre-mutation state is required")
        receipt = self._dispatcher.dispatch(operation_id, {"value": value}, approval_ref=approval_ref,
                                            idempotency_key=idempotency_key)
        after = self._adapter.read()
        if after["status"] != "ok":
            raise MetroHAError("independent state verification failed")
        observed = next(item for item in after["devices"] if item["alias"] == alias)
        if action == "power" and observed["on"] is not bool(value):
            raise MetroHAError("independent state verification did not match requested power")
        if action == "brightness":
            if observed["brightness"] != value:
                raise MetroHAError("independent state verification did not match requested brightness")
        return {"status": "verified", "receipt": receipt, "state": after}
