"""Public-safe contract helpers for the EXO desk alarm integration.

No network client is implemented here.  Runtime code must provide an authenticated
HA adapter and may only resolve the target through the reviewed registry mapping.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


ALARM_ENTITY = "input_boolean.desk_weekday_alarm"
DESK_DEVICE_ID = "desk-light"
READ_OPERATION_ID = "exo_desk_alarm_read_v1"
WRITE_OPERATION_ID = "exo_desk_alarm_set_v1"


class AlarmOperationError(RuntimeError):
    pass


class HomeAssistantAlarmAdapter(Protocol):
    authenticated: bool

    def read_boolean(self, entity_id: str) -> bool: ...

    def set_boolean(self, entity_id: str, desired: bool) -> None: ...


@dataclass(frozen=True)
class DeskRegistryEntry:
    device_id: str
    ha_entity_id: str


DESK_REGISTRY = (
    DeskRegistryEntry(device_id=DESK_DEVICE_ID, ha_entity_id="light.desk_light"),
)


def resolve_desk_target(device_id: str = DESK_DEVICE_ID) -> str:
    matches = [item.ha_entity_id for item in DESK_REGISTRY if item.device_id == device_id]
    if len(matches) != 1:
        raise AlarmOperationError("desk target must resolve to exactly one registered entity")
    return matches[0]


def read_alarm(adapter: HomeAssistantAlarmAdapter) -> bool:
    _require_authenticated(adapter)
    return adapter.read_boolean(ALARM_ENTITY)


def set_alarm(adapter: HomeAssistantAlarmAdapter, desired: bool) -> bool:
    """Write an explicit state and independently read it back; never be optimistic."""
    _require_authenticated(adapter)
    if type(desired) is not bool:
        raise AlarmOperationError("desired must be a boolean")
    adapter.set_boolean(ALARM_ENTITY, desired)
    observed = adapter.read_boolean(ALARM_ENTITY)
    if observed is not desired:
        raise AlarmOperationError("Home Assistant readback did not match desired state")
    return observed


def _require_authenticated(adapter: HomeAssistantAlarmAdapter) -> None:
    if not adapter.authenticated:
        raise AlarmOperationError("authenticated Home Assistant adapter required")
