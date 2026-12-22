from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

import pytest

from core.exo_course_vacation_gate import (
    CourseVacationGate,
    GERMAN_COURSE_SOURCE,
    berlin_service_day,
    has_course_vacation,
)
from scripts.transform_exo_course_vacation_gate import transform


DAY = date(2026, 12, 22)


def calendar(events=(), **changes):
    value = {
        "source": GERMAN_COURSE_SOURCE,
        "day": DAY.isoformat(),
        "configured": True,
        "available": True,
        "stale": False,
        "events": list(events),
    }
    value.update(changes)
    return value


def event(title="Канікули", start="2026-12-22", end="2026-12-23", **changes):
    value = {"title": title, "start": start, "end": end, "all_day": True}
    value.update(changes)
    return value


def transit():
    return {
        "available": True,
        "departures": [{"line": "M4", "destination": "Center"}],
        "routes": [
            {"destinationKey": "courses", "destination": "German course"},
            {"destinationKey": "work", "destination": "Work"},
        ],
    }


@pytest.mark.parametrize(
    "candidate",
    ["КАНІКУЛИ", "Канікули"],
)
def test_exact_unicode_normalized_case_insensitive_title(candidate) -> None:
    assert has_course_vacation(calendar([event(candidate)]), DAY)
    assert not has_course_vacation(calendar([event(candidate + " 2026")]), DAY)
    assert not has_course_vacation(calendar([event("Public holiday")]), DAY)


def test_today_and_multi_day_half_open_boundaries_and_cancellation() -> None:
    assert has_course_vacation(calendar([event()]), DAY)
    assert has_course_vacation(calendar([event(start="2026-12-20", end="2026-12-24")]), DAY)
    assert not has_course_vacation(calendar([event(start="2026-12-20", end="2026-12-22")]), DAY)
    assert not has_course_vacation(calendar([event(status="cancelled")]), DAY)


def test_different_source_never_becomes_course_vacation() -> None:
    public_holiday = calendar([event()], source="german-public-holidays")
    assert not has_course_vacation(public_holiday, DAY)
    result = CourseVacationGate().project(transit(), public_holiday, service_day=DAY)
    assert result.vacation is None
    assert result.course_routine_suppressed is False
    assert result.calendar_state == "unavailable"


def test_positive_suppresses_only_courses_and_preserves_departures() -> None:
    source = transit()
    result = CourseVacationGate().project(source, calendar([event()]), service_day=DAY)
    assert result.course_routine_suppressed is True
    assert result.to_mapping()["serviceDayEnd"] == 1797980400000
    assert result.transit["routes"] == [{"destinationKey": "work", "destination": "Work"}]
    assert result.transit["departures"] == source["departures"]
    assert source["routes"][0]["destinationKey"] == "courses"


@pytest.mark.parametrize(
    "unavailable,state",
    [
        (None, "loading"),
        (calendar([], available=False), "unavailable"),
        (calendar([], stale=True), "stale"),
        (calendar([], pair_required=True), "pair_required"),
    ],
)
def test_unknown_without_evidence_preserves_weekday_route_with_truthful_status(unavailable, state) -> None:
    result = CourseVacationGate().project(transit(), unavailable, service_day=DAY)
    assert result.calendar_state == state
    assert result.vacation is None
    assert result.course_routine_suppressed is False
    assert len(result.transit["routes"]) == 2


def test_refresh_preserves_same_day_positive_then_later_valid_negative_recovers() -> None:
    gate = CourseVacationGate()
    positive = gate.project(transit(), calendar([event()]), service_day=DAY)
    refreshing = gate.project(transit(), None, service_day=DAY)
    stale = gate.project(transit(), calendar([], stale=True), service_day=DAY)
    recovered = gate.project(transit(), calendar([]), service_day=DAY)
    assert positive.course_routine_suppressed
    assert refreshing.course_routine_suppressed and refreshing.used_preserved_positive
    assert stale.course_routine_suppressed and stale.used_preserved_positive
    assert recovered.vacation is False and not recovered.course_routine_suppressed


def test_positive_does_not_cross_rollover_weekend_or_next_service_day() -> None:
    gate = CourseVacationGate()
    gate.project(transit(), calendar([event()]), service_day=DAY)
    next_day = DAY.replace(day=23)
    unknown = gate.project(transit(), None, service_day=next_day)
    weekend = gate.project({"available": True, "departures": [1], "routes": []}, None, service_day=date(2026, 12, 26))
    assert not unknown.course_routine_suppressed
    assert unknown.vacation is None
    assert weekend.transit == {"available": True, "departures": [1], "routes": []}


def test_berlin_day_and_view_next_day_cover_midnight_year_and_dst() -> None:
    assert berlin_service_day(datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc)) == date(2027, 1, 1)
    assert berlin_service_day(datetime(2026, 3, 29, 0, 30, tzinfo=timezone.utc), 1) == date(2026, 3, 30)
    assert berlin_service_day(datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc)) == date(2026, 10, 25)


def test_transform_is_exact_hash_anchor_guarded_and_idempotent(tmp_path: Path) -> None:
    source = '<div data-route-key="courses">route</div><div id="transport-status"></div></body>'
    route = '<div data-route-key="courses">'
    transformed = transform(source, route_anchor=route, status_anchor='<div id="transport-status"></div>',
                            script_anchor="</body>", javascript="safe();")
    assert transformed.count('data-skeleton-integration="exo-course-vacation-gate-v1"') == 1
    assert transform(transformed, route_anchor="missing", status_anchor="missing", script_anchor="missing", javascript="x") == transformed
    with pytest.raises(ValueError, match="exactly once"):
        transform(source + source, route_anchor=route, status_anchor='<div id="transport-status"></div>', script_anchor="</body>", javascript="x")

    source_path = tmp_path / "private.html"
    output_path = tmp_path / "staged.html"
    js_path = tmp_path / "gate.js"
    source_path.write_text(source, encoding="utf-8")
    js_path.write_text("safe();", encoding="utf-8")
    manifest = {
        "source": str(source_path), "output": str(output_path), "sha256": "0" * 64,
        "route_anchor": route, "status_anchor": '<div id="transport-status"></div>',
        "script_anchor": "</body>", "javascript": str(js_path),
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    run = subprocess.run([sys.executable, "scripts/transform_exo_course_vacation_gate.py", "--manifest", str(manifest_path)], capture_output=True, text=True)
    assert run.returncode != 0 and not output_path.exists()


def test_es5_client_uses_one_authenticated_projection_without_old_placeholder() -> None:
    source = Path("web/exo-metro/course-vacation-gate.js").read_text(encoding="utf-8")
    assert "XMLHttpRequest" in source and "withCredentials = true" in source
    assert "/api/exo/metro/course-routine" in source
    assert "lastPositiveUntil" in source
    assert "formatToParts" not in source
    assert "=>" not in source and "fetch(" not in source
    assert "вихідні календаря ще не підключені" not in source
