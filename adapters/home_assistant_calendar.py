from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo


BERLIN = ZoneInfo("Europe/Berlin")
ALLOWED_COLORS = frozenset(
    {"blue", "green", "orange", "pink", "purple", "red", "teal", "yellow"}
)


class HomeAssistantCalendarError(RuntimeError):
    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


class RegisteredHAReadPath(Protocol):
    """The already-authorized HA read path; it owns host and credential selection."""

    def calendar_entities(self) -> Sequence[Mapping[str, Any]]: ...

    def calendar_events(
        self, entity_id: str, *, start: datetime, end: datetime
    ) -> Sequence[Mapping[str, Any]]: ...


@dataclass(frozen=True, slots=True)
class CalendarEvent:
    title: str
    start: str
    end: str
    all_day: bool
    color: str

    def to_public_mapping(self) -> dict[str, object]:
        # This is deliberately an allowlist, not a copy of the HA object.
        return {
            "title": self.title,
            "start": self.start,
            "end": self.end,
            "all_day": self.all_day,
            "color": self.color,
        }


class HomeAssistantCalendarAdapter:
    """Bounded read-only projection of one operator-selected Google calendar.

    Home Assistant performs OAuth and recurrence expansion.  This adapter never
    accepts a host, token, account, calendar, or owner from an HTTP request.
    """

    def __init__(
        self,
        read_path: RegisteredHAReadPath,
        *,
        selected_entity_id: str,
        display_color: str = "blue",
    ) -> None:
        if not _valid_entity_id(selected_entity_id):
            raise HomeAssistantCalendarError("CALENDAR_ENTITY_INVALID")
        if display_color not in ALLOWED_COLORS:
            raise HomeAssistantCalendarError("CALENDAR_COLOR_INVALID")
        self._read_path = read_path
        self._entity_id = selected_entity_id
        self._color = display_color

    def verify_google_provenance(self) -> None:
        matches = [
            row
            for row in self._read_path.calendar_entities()
            if row.get("entity_id") == self._entity_id
        ]
        if len(matches) != 1:
            raise HomeAssistantCalendarError("CALENDAR_NOT_CONFIGURED")
        row = matches[0]
        # Entity-registry evidence is required. Friendly names/state attributes
        # are user-controlled and are not acceptable provenance.
        if (
            row.get("platform") != "google"
            or not isinstance(row.get("config_entry_id"), str)
            or not row["config_entry_id"]
            or row.get("disabled_by") is not None
            or row.get("hidden_by") is not None
        ):
            raise HomeAssistantCalendarError("CALENDAR_PROVENANCE_UNVERIFIED")

    def events_for_day(self, day: date) -> tuple[CalendarEvent, ...]:
        if not isinstance(day, date) or isinstance(day, datetime):
            raise HomeAssistantCalendarError("CALENDAR_DAY_INVALID")
        self.verify_google_provenance()
        start = datetime.combine(day, time.min, tzinfo=BERLIN)
        end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=BERLIN)
        rows = self._read_path.calendar_events(self._entity_id, start=start, end=end)
        if len(rows) > 500:
            raise HomeAssistantCalendarError("CALENDAR_RESPONSE_TOO_LARGE")
        result: list[CalendarEvent] = []
        for row in rows:
            event = _normalize_event(row, start=start, end=end, color=self._color)
            if event is not None:
                result.append(event)
        result.sort(key=lambda item: (item.start, item.end, item.title))
        return tuple(result)


def _normalize_event(
    row: Mapping[str, Any], *, start: datetime, end: datetime, color: str
) -> CalendarEvent | None:
    if not isinstance(row, Mapping):
        raise HomeAssistantCalendarError("CALENDAR_RESPONSE_MALFORMED")
    if row.get("status") == "cancelled":
        return None
    title = row.get("summary")
    raw_start = row.get("start")
    raw_end = row.get("end")
    if not isinstance(title, str) or not title.strip() or len(title) > 300:
        raise HomeAssistantCalendarError("CALENDAR_RESPONSE_MALFORMED")
    if not isinstance(raw_start, Mapping) or not isinstance(raw_end, Mapping):
        raise HomeAssistantCalendarError("CALENDAR_RESPONSE_MALFORMED")
    all_day = "date" in raw_start
    key = "date" if all_day else "dateTime"
    if set(raw_start).isdisjoint({key}) or set(raw_end).isdisjoint({key}):
        raise HomeAssistantCalendarError("CALENDAR_RESPONSE_MALFORMED")
    event_start = _parse_boundary(raw_start.get(key), all_day=all_day)
    event_end = _parse_boundary(raw_end.get(key), all_day=all_day)
    if event_end <= event_start:
        raise HomeAssistantCalendarError("CALENDAR_RESPONSE_MALFORMED")
    # HA normally clips its result. Enforce overlap ourselves so a faulty
    # upstream cannot broaden this day's response.
    if event_start >= end or event_end <= start:
        return None
    return CalendarEvent(
        title=" ".join(title.split()),
        start=_local_value(event_start, all_day),
        end=_local_value(event_end, all_day),
        all_day=all_day,
        color=color,
    )


def _parse_boundary(value: Any, *, all_day: bool) -> datetime:
    if not isinstance(value, str):
        raise HomeAssistantCalendarError("CALENDAR_RESPONSE_MALFORMED")
    try:
        if all_day:
            return datetime.combine(date.fromisoformat(value), time.min, tzinfo=BERLIN)
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HomeAssistantCalendarError("CALENDAR_RESPONSE_MALFORMED") from exc
    if parsed.tzinfo is None:
        raise HomeAssistantCalendarError("CALENDAR_RESPONSE_MALFORMED")
    return parsed.astimezone(BERLIN)


def _local_value(value: datetime, all_day: bool) -> str:
    local = value.astimezone(BERLIN)
    return local.date().isoformat() if all_day else local.isoformat(timespec="minutes")


def _valid_entity_id(value: object) -> bool:
    if not isinstance(value, str) or not value.startswith("calendar.") or len(value) > 128:
        return False
    return all(char.islower() or char.isdigit() or char == "_" for char in value[9:])
