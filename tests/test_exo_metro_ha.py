from __future__ import annotations

from pathlib import Path
import subprocess

import pytest

from core.exo_metro_ha import MetroHAError, MetroHAMutationGate, MetroHARegistry, MetroHAStateAdapter


IDS = {"desk": "light.private_a", "tv_backlight": "light.private_b", "lava": "light.private_c", "television": "media_player.private_d"}


class Session:
    def __init__(self) -> None:
        self.fail = False
        self.calls: list[str] = []

    def get_state(self, entity_id: str):
        self.calls.append(entity_id)
        if self.fail:
            raise TimeoutError("synthetic timeout")
        if entity_id == IDS["television"]:
            return {"state": "off", "attributes": {"access_token": "must-not-leak"}}
        return {"state": "on", "attributes": {"brightness": 128, "friendly_name": "private"}}


class Dispatch:
    def __init__(self) -> None:
        self.calls = []

    def dispatch(self, operation_id, payload, *, approval_ref, idempotency_key):
        self.calls.append((operation_id, payload, approval_ref, idempotency_key))
        return {"status": "idempotent", "operation_id": operation_id}


def test_read_projection_is_exact_and_never_leaks_private_fields() -> None:
    session = Session()
    result = MetroHAStateAdapter(session, MetroHARegistry(IDS), clock=lambda: 100).read()

    assert result["status"] == "ok"
    assert [item["alias"] for item in result["devices"]] == ["desk", "tv_backlight", "lava", "television"]
    assert result["devices"][0] == {"alias": "desk", "available": True, "on": True, "brightness": 50}
    assert result["devices"][3]["brightness"] is None
    assert result["mutations_enabled"] is False
    assert "private" not in repr(result)
    assert "token" not in repr(result).lower()


def test_unavailable_state_has_no_speculative_power_or_brightness() -> None:
    session = Session()
    session.get_state = lambda _entity: {"state": "unavailable", "attributes": {"brightness": 200}}
    result = MetroHAStateAdapter(session, MetroHARegistry(IDS)).read()

    assert all(item == {"alias": item["alias"], "available": False, "on": None, "brightness": None}
               for item in result["devices"])


def test_error_without_cache_and_stale_cache_fail_closed() -> None:
    session = Session()
    adapter = MetroHAStateAdapter(session, MetroHARegistry(IDS), clock=lambda: 100)
    assert adapter.read()["status"] == "ok"
    session.fail = True
    stale = adapter.read()
    assert (stale["status"], stale["stale"], stale["mutations_enabled"], stale["error"]) == (
        "stale", True, False, "state_refresh_failed")

    empty = MetroHAStateAdapter(session, MetroHARegistry(IDS), clock=lambda: 200).read()
    assert empty["status"] == "error" and empty["devices"] == []


def test_registry_rejects_missing_or_arbitrary_aliases() -> None:
    with pytest.raises(MetroHAError, match="confirmed"):
        MetroHARegistry({"desk": "light.one"})
    with pytest.raises(MetroHAError, match="non-allowlisted"):
        MetroHARegistry(IDS, {"other": {"power": "bad"}})


def test_mutations_require_approval_idempotency_and_registered_device_operation() -> None:
    adapter = MetroHAStateAdapter(Session(), MetroHARegistry(IDS))
    gate = MetroHAMutationGate(adapter, MetroHARegistry(IDS))
    with pytest.raises(MetroHAError, match="approval"):
        gate.mutate("desk", "power", False, approval_ref=None, idempotency_key="same")
    with pytest.raises(MetroHAError, match="idempotency"):
        gate.mutate("desk", "power", False, approval_ref="approved", idempotency_key=None)
    with pytest.raises(MetroHAError, match="registered"):
        gate.mutate("desk", "power", False, approval_ref="approved", idempotency_key="same")


def test_synthetic_future_dispatch_uses_registered_operation_and_verifies_state() -> None:
    session, dispatcher = Session(), Dispatch()
    registry = MetroHARegistry(IDS, {"desk": {"power": "metro_desk_power_v1"}})
    gate = MetroHAMutationGate(MetroHAStateAdapter(session, registry), registry, dispatcher)

    result = gate.mutate("desk", "power", True, approval_ref="operator-approval", idempotency_key="request-1")

    assert result["status"] == "verified"
    assert dispatcher.calls == [("metro_desk_power_v1", {"value": True}, "operator-approval", "request-1")]
    assert len(session.calls) == 8  # independent full reads before and after dispatch


def test_browser_controls_are_es5_same_origin_debounced_and_read_only_by_default() -> None:
    root = Path(__file__).resolve().parents[1]
    script = (root / "web/exo-metro/ha-controls.js").read_text(encoding="utf-8")
    html = (root / "web/exo-metro/ha-controls.html").read_text(encoding="utf-8")
    subprocess.run(["node", "--check", str(root / "web/exo-metro/ha-controls.js")], check=True)
    for token in ("const ", "let ", "=>", "fetch(", "type=\"module\""):
        assert token not in script
    assert 'xhr.open("GET", "/api/home/state", true)' in script
    assert "350" in script and "idempotency" not in html.lower()
    assert "mutations_enabled === true" in script
    assert html.count(" disabled") == 2
    assert "Вимкнути все світло" in html and "Вимкнути телевізор" in html
    for label in ("Ніч", "Відпочинок", "Читання", "Робота", "Максимум", "Ambilight", "Лава"):
        assert label in script
