from __future__ import annotations

from datetime import date

import pytest

from adapters.home_assistant_calendar import (
    HomeAssistantCalendarAdapter,
    HomeAssistantCalendarError,
)
from core.exo_metro_calendar import ExoMetroCalendarService, build_calendar_router


class SyntheticHA:
    def __init__(self) -> None:
        self.fail = False
        self.registry = [
            {
                "entity_id": "calendar.selected_owner",
                "platform": "google",
                "config_entry_id": "synthetic-entry",
                "disabled_by": None,
                "hidden_by": None,
            }
        ]
        self.rows = [
            {
                "summary": "Dentist",
                "start": {"dateTime": "2026-03-29T08:30:00+02:00"},
                "end": {"dateTime": "2026-03-29T09:15:00+02:00"},
                "description": "must not escape",
                "location": "must not escape",
                "attendees": [{"email": "private@example.invalid"}],
                "account_id": "private-account",
            },
            {
                "summary": "Cancelled recurring instance",
                "status": "cancelled",
                "start": {"dateTime": "2026-03-29T10:00:00+02:00"},
                "end": {"dateTime": "2026-03-29T11:00:00+02:00"},
            },
            {
                "summary": "Holiday",
                "start": {"date": "2026-03-29"},
                "end": {"date": "2026-03-30"},
            },
        ]
        self.boundaries = None

    def calendar_entities(self):
        if self.fail:
            raise HomeAssistantCalendarError("HA_UNAVAILABLE")
        return self.registry

    def calendar_events(self, entity_id, *, start, end):
        if self.fail:
            raise HomeAssistantCalendarError("HA_UNAVAILABLE")
        assert entity_id == "calendar.selected_owner"
        self.boundaries = (start, end)
        return self.rows


def _service(ha: SyntheticHA, *, now=None, cache_seconds=180):
    return ExoMetroCalendarService(
        HomeAssistantCalendarAdapter(
            ha, selected_entity_id="calendar.selected_owner", display_color="purple"
        ),
        today=lambda: date(2026, 3, 29),
        clock=(lambda: now[0]) if now is not None else (lambda: 0.0),
        cache_seconds=cache_seconds,
    )


def test_projection_is_bounded_cancellation_aware_and_uses_berlin_day() -> None:
    ha = SyntheticHA()
    result = _service(ha).read(0)

    assert result["configured"] is True
    assert result["stale"] is False
    assert len(result["events"]) == 2
    assert result["events"][0] == {
        "title": "Holiday",
        "start": "2026-03-29",
        "end": "2026-03-30",
        "all_day": True,
        "color": "purple",
    }
    serialized = repr(result)
    for private_value in ("must not escape", "private@example.invalid", "private-account"):
        assert private_value not in serialized
    start, end = ha.boundaries
    assert start.isoformat() == "2026-03-29T00:00:00+01:00"
    assert end.isoformat() == "2026-03-30T00:00:00+02:00"


def test_unverified_calendar_provenance_fails_closed() -> None:
    ha = SyntheticHA()
    ha.registry[0]["platform"] = "local"
    adapter = HomeAssistantCalendarAdapter(ha, selected_entity_id="calendar.selected_owner")

    with pytest.raises(HomeAssistantCalendarError, match="CALENDAR_PROVENANCE_UNVERIFIED"):
        adapter.events_for_day(date(2026, 3, 29))


def test_cache_returns_stale_on_failure_then_reports_failure_without_cache() -> None:
    clock = [0.0]
    ha = SyntheticHA()
    service = _service(ha, now=clock, cache_seconds=120)
    fresh = service.read(0)
    clock[0] = 121.0
    ha.fail = True

    stale = service.read(0)
    no_cache = service.read(1)

    assert stale["stale"] is True and stale["available"] is True
    assert stale["events"] == fresh["events"]
    assert no_cache["stale"] is True and no_cache["available"] is False
    assert no_cache["events"] == []


def test_not_configured_is_distinct_from_empty() -> None:
    unconfigured = ExoMetroCalendarService(None, today=lambda: date(2026, 3, 29)).read(0)
    ha = SyntheticHA()
    ha.rows = []
    empty = _service(ha).read(0)

    assert unconfigured["configured"] is False
    assert empty["configured"] is True and empty["events"] == []


def test_endpoint_denies_missing_or_invalid_device_session_and_bounds_days() -> None:
    fastapi = pytest.importorskip("fastapi")
    testclient = pytest.importorskip("fastapi.testclient")
    app = fastapi.FastAPI()
    app.include_router(
        build_calendar_router(_service(SyntheticHA()), lambda cookie, peer: cookie == "valid-device")
    )
    client = testclient.TestClient(app)

    assert client.get("/api/exo/metro/calendar").status_code == 401
    assert client.get(
        "/api/exo/metro/calendar", cookies={"exo_device_session": "wrong"}
    ).status_code == 401
    assert client.get(
        "/api/exo/metro/calendar?day=5", cookies={"exo_device_session": "valid-device"}
    ).status_code == 422
    allowed = client.get(
        "/api/exo/metro/calendar?day=0", cookies={"exo_device_session": "valid-device"}
    )
    assert allowed.status_code == 200
    assert allowed.headers["cache-control"] == "no-store"
    assert set(allowed.json()["events"][0]) == {"title", "start", "end", "all_day", "color"}


def test_old_safari_client_uses_es5_xhr_without_embedded_credentials() -> None:
    source = (pytest.importorskip("pathlib").Path("web/exo-metro/calendar.js")).read_text()
    assert "XMLHttpRequest" in source
    assert "withCredentials = true" in source
    assert "fetch(" not in source
    assert "Authorization" not in source
    assert "token" not in source.lower()
    assert "=>" not in source
