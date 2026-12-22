from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
import yaml

from core.exo_desk_alarm import (
    ALARM_ENTITY,
    AlarmOperationError,
    read_alarm,
    resolve_desk_target,
    set_alarm,
)
from scripts.transform_exo_panel_alarm import MARKER, transform


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "exo_desk_alarm"


class FakeHA:
    def __init__(self, state: bool = True, authenticated: bool = True, stale: bool = False):
        self.state = state
        self.authenticated = authenticated
        self.stale = stale
        self.writes: list[tuple[str, bool]] = []

    def read_boolean(self, entity_id: str) -> bool:
        assert entity_id == ALARM_ENTITY
        return self.state

    def set_boolean(self, entity_id: str, desired: bool) -> None:
        self.writes.append((entity_id, desired))
        if not self.stale:
            self.state = desired


def _package() -> dict:
    return yaml.safe_load((CONFIG / "home_assistant_package.yaml").read_text())


def _fires(at: datetime, enabled: bool) -> str | None:
    if not enabled or at.weekday() > 4:
        return None
    if at.strftime("%H:%M") == "07:30":
        return "on"
    if at.strftime("%H:%M") == "08:00":
        return "off"
    return None


def test_fixed_weekday_schedule_and_disabled_weekend_exclusion() -> None:
    monday = datetime(2026, 12, 21, 7, 30)
    assert _fires(monday, True) == "on"
    assert _fires(monday.replace(hour=8, minute=0), True) == "off"
    assert _fires(monday, False) is None
    assert _fires(datetime(2026, 12, 20, 7, 30), True) is None
    package = _package()
    automations = package["automation"]
    assert [a["triggers"][0]["at"] for a in automations] == ["07:30:00", "08:00:00"]
    assert all(a["conditions"][1]["entity_id"] == ALARM_ENTITY for a in automations)
    assert automations[0]["actions"][0]["data"]["brightness_pct"] == 100


def test_persistent_toggle_has_no_restart_overriding_initial_value() -> None:
    toggle = _package()["input_boolean"]["desk_weekday_alarm"]
    assert toggle["name"] == "Будильник"
    assert "initial" not in toggle


def test_exact_registry_target_and_authenticated_independent_readback() -> None:
    assert resolve_desk_target() == "light.desk_light"
    adapter = FakeHA(False)
    assert read_alarm(adapter) is False
    assert set_alarm(adapter, True) is True
    assert adapter.writes == [(ALARM_ENTITY, True)]
    with pytest.raises(AlarmOperationError, match="readback"):
        set_alarm(FakeHA(False, stale=True), True)
    with pytest.raises(AlarmOperationError, match="authenticated"):
        read_alarm(FakeHA(authenticated=False))


def test_dashboard_and_panel_are_synchronized_nonoptimistic_and_legacy_safe() -> None:
    dashboard = yaml.safe_load((CONFIG / "dashboard.yaml").read_text())
    assert dashboard["entities"][0] == {"entity": ALARM_ENTITY, "name": "Будильник"}
    script = (CONFIG / "panel_alarm.js").read_text()
    css = (CONFIG / "panel_alarm.css").read_text()
    assert "XMLHttpRequest" in script and "fetch(" not in script
    assert "X-CSRF-Token" in script
    assert "{desired: desired}" in script
    assert script.count("request('GET'") >= 2
    assert "window.setInterval(refresh, 30000)" in script
    assert "table-layout: fixed" in css and "width: 25%" in css
    for unsupported in ("=>", "const ", "let ", "classList"):
        assert unsupported not in script


def test_guarded_transform_preserves_presets_routes_and_pairing_and_is_idempotent() -> None:
    source = """<html><head></head><body data-route='/paired/session'>
<button id='options'>Опції</button><div class='desk-presets'>
<button>A</button><button>B</button><button id='third'>C</button></div>
<script>window.pairingToken = sessionStorage.getItem('pairing');</script></body></html>"""
    anchors = {
        "after_third_preset": "<button id='third'>C</button>",
        "options_button": "<button id='options'>Опції</button>",
        "head_close": "</head>",
        "body_close": "</body>",
    }
    output = transform(source, anchors, "CSS", "JS")
    assert output.count("class=\"desk-preset exo-alarm\"") == 1
    assert all(text in output for text in (">A<", ">B<", ">C<", ">Режими<"))
    assert "data-route='/paired/session'" in output
    assert "sessionStorage.getItem('pairing')" in output
    assert transform(output, anchors, "CSS", "JS") == output
    assert output.count(MARKER) == 1
    with pytest.raises(ValueError, match="exactly once"):
        transform(source + anchors["head_close"], anchors, "CSS", "JS")
