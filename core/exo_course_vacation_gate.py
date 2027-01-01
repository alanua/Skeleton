"""Compose the private course calendar projection with the EXO transit model.

This module is deliberately transport- and credential-free.  The caller must
bind ``GERMAN_COURSE_SOURCE`` to the already registered Home Assistant Google
calendar adapter; a source identity supplied by a browser is never trusted.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from threading import Lock
from typing import Any, Mapping
import unicodedata
from zoneinfo import ZoneInfo


BERLIN = ZoneInfo("Europe/Berlin")
GERMAN_COURSE_SOURCE = "german-course-calendar"
COURSES_ROUTE_KEY = "courses"
VACATION_TITLE = "Канікули"


def berlin_service_day(now: datetime, day_offset: int = 0) -> date:
    """Return the viewed route service day, including UTC/DST/year rollover."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if type(day_offset) is not int or not 0 <= day_offset <= 4:
        raise ValueError("day_offset must be 0..4")
    return now.astimezone(BERLIN).date() + timedelta(days=day_offset)


def normalized_title(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return unicodedata.normalize("NFKC", value).casefold()


def _boundary(value: object, *, end: bool = False) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        if len(value) == 10:
            return datetime.combine(date.fromisoformat(value), time.min, tzinfo=BERLIN)
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(BERLIN)


def event_covers_day(event: Mapping[str, Any], service_day: date) -> bool:
    """Use half-open calendar boundaries; all-day end dates are exclusive."""
    if event.get("status") == "cancelled":
        return False
    start = _boundary(event.get("start"))
    end = _boundary(event.get("end"), end=True)
    if start is None or end is None or end <= start:
        return False
    day_start = datetime.combine(service_day, time.min, tzinfo=BERLIN)
    day_end = datetime.combine(service_day + timedelta(days=1), time.min, tzinfo=BERLIN)
    return start < day_end and end > day_start


def has_course_vacation(calendar: Mapping[str, Any], service_day: date) -> bool:
    """Evaluate only a fresh, exact-day projection from the bound course source."""
    if calendar.get("source") != GERMAN_COURSE_SOURCE:
        return False
    if calendar.get("day") != service_day.isoformat():
        return False
    events = calendar.get("events")
    if not isinstance(events, list):
        return False
    expected = normalized_title(VACATION_TITLE)
    return any(
        isinstance(event, Mapping)
        and normalized_title(event.get("title")) == expected
        and event_covers_day(event, service_day)
        for event in events
    )


def _calendar_state(calendar: Mapping[str, Any] | None, service_day: date) -> str:
    if calendar is None or calendar.get("loading") is True:
        return "loading"
    if calendar.get("pair_required") is True:
        return "pair_required"
    if calendar.get("configured") is not True:
        return "unavailable"
    if calendar.get("available") is not True:
        return "unavailable"
    if calendar.get("stale") is True:
        return "stale"
    if calendar.get("source") != GERMAN_COURSE_SOURCE:
        return "unavailable"
    if calendar.get("day") != service_day.isoformat():
        return "stale"
    if not isinstance(calendar.get("events"), list):
        return "unavailable"
    return "vacation" if has_course_vacation(calendar, service_day) else "course_day"


@dataclass(frozen=True)
class VacationProjection:
    service_day: str
    service_day_end: int
    calendar_state: str
    vacation: bool | None
    course_routine_suppressed: bool
    used_preserved_positive: bool
    transit: dict[str, Any]

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schema": "exo.metro.course_vacation_gate.v1",
            "serviceDay": self.service_day,
            "serviceDayEnd": self.service_day_end,
            "calendarState": self.calendar_state,
            "vacation": self.vacation,
            "courseRoutineSuppressed": self.course_routine_suppressed,
            "usedPreservedPositive": self.used_preserved_positive,
            "transit": self.transit,
        }


class CourseVacationGate:
    """One stable projection with same-day positive retention during refresh."""

    def __init__(self) -> None:
        self._positive_day: date | None = None
        self._lock = Lock()

    def project(
        self,
        transit: Mapping[str, Any],
        calendar: Mapping[str, Any] | None,
        *,
        service_day: date,
    ) -> VacationProjection:
        state = _calendar_state(calendar, service_day)
        with self._lock:
            if state == "vacation":
                self._positive_day = service_day
            elif state == "course_day" and self._positive_day == service_day:
                self._positive_day = None
            preserved = state not in ("vacation", "course_day") and self._positive_day == service_day
            suppress = state == "vacation" or preserved
        result = deepcopy(dict(transit))
        routes = result.get("routes")
        if suppress and isinstance(routes, list):
            result["routes"] = [
                route for route in routes
                if not isinstance(route, Mapping) or route.get("destinationKey") != COURSES_ROUTE_KEY
            ]
        # Departures and all non-course routes remain byte-for-byte values in
        # the copied public projection. Unknown calendar state does not invent
        # either vacation or confirmed lessons.
        vacation: bool | None = True if suppress else (False if state == "course_day" else None)
        return VacationProjection(
            service_day=service_day.isoformat(),
            service_day_end=int(datetime.combine(
                service_day + timedelta(days=1), time.min, tzinfo=BERLIN
            ).timestamp() * 1000),
            calendar_state=state,
            vacation=vacation,
            course_routine_suppressed=suppress,
            used_preserved_positive=preserved,
            transit=result,
        )
