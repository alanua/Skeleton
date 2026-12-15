from __future__ import annotations

import math

import pytest

from core.exo_metro_tv import (
    ExoMetroTvController,
    PanelAuthority,
    TV_REMOTE_CONTROL_PATH,
    TV_REMOTE_STATUS_PATH,
    TV_SEEK_PATH,
    TV_STATUS_PATH,
    TvControlError,
)


class SyntheticGateway:
    """Isolated signed-gateway double; it never reaches a media runtime."""

    def __init__(self) -> None:
        self.mode = "mpv"
        self.active = True
        self.playing = True
        self.position = 120.0
        self.duration = 3600.0
        self.live = False
        self.seekable = True
        self.identity = "item-a"
        self.calls = []

    def get(self, path):
        self.calls.append(("GET", path, None))
        if path == TV_STATUS_PATH:
            return {"endpoint_id": "home_edge_tv", "mode": self.mode, "active": self.active,
                    "job_id": self.identity, "media_type": "video"}
        assert path == TV_REMOTE_STATUS_PATH
        return {"active": self.active, "playing": self.playing, "position_seconds": self.position,
                "duration_seconds": self.duration, "is_live": self.live, "is_seekable": self.seekable,
                "job_id": self.identity, "media_type": "video"}

    def post(self, path, body):
        self.calls.append(("POST", path, dict(body)))
        if path == TV_SEEK_PATH:
            self.position = float(body["position"])
        elif path == TV_REMOTE_CONTROL_PATH and body["action"] == "playpause":
            self.playing = not self.playing
        elif path == TV_REMOTE_CONTROL_PATH and body["action"] == "back":
            self.position = max(0, self.position - 15)
        elif path == TV_REMOTE_CONTROL_PATH and body["action"] == "forward":
            self.position = min(self.duration, self.position + 15)
        return {"accepted": True}


@pytest.fixture
def authority():
    return PanelAuthority(True, True, "csrf-current", "https://panel.test", "panel-session-a")


@pytest.fixture
def setup_controller():
    gateway = SyntheticGateway()
    audits = []
    controller = ExoMetroTvController(gateway, b"k" * 32, clock=lambda: 1000.0, audit=audits.append)
    return controller, gateway, audits


def operation(state, action="playpause", request_id="request-0001", **extra):
    return {"action": action, "request_id": request_id, "media_context": state["media_context"], **extra}


def assert_error(code, callback):
    with pytest.raises(TvControlError) as caught:
        callback()
    assert caught.value.code == code


def test_state_requires_auth_and_is_sanitized(setup_controller, authority):
    controller, _, _ = setup_controller
    assert_error("authentication_required", lambda: controller.state(PanelAuthority(False, True, "x", "https://panel.test", "panel-session-a")))
    state = controller.state(authority)
    assert set(state) == {"available", "paused", "position_seconds", "duration_seconds", "seekable",
                          "media_context", "checked_at", "csrf"}
    assert state["available"] and state["paused"] is False and state["duration_seconds"] == 3600
    assert "item-a" not in str(state)


def test_csrf_origin_and_operator_gate_precede_mutation(setup_controller, authority):
    controller, gateway, _ = setup_controller
    state = controller.state(authority)
    baseline = len(gateway.calls)
    for expected, auth, origin, csrf in (
        ("operator_approval_required", PanelAuthority(True, False, "csrf-current", "https://panel.test", "panel-session-a"), "https://panel.test", "csrf-current"),
        ("same_origin_required", authority, "https://evil.test", "csrf-current"),
        ("csrf_invalid", authority, "https://panel.test", "wrong"),
    ):
        assert_error(expected, lambda auth=auth, origin=origin, csrf=csrf: controller.operate(
            auth, origin=origin, csrf=csrf, body=operation(state)))
    assert len(gateway.calls) == baseline


def test_stale_mode_and_item_fences(setup_controller, authority):
    controller, gateway, _ = setup_controller
    state = controller.state(authority)
    gateway.identity = "item-b"
    assert_error("media_context_changed", lambda: controller.operate(
        authority, origin="https://panel.test", csrf="csrf-current", body=operation(state)))
    state = controller.state(authority)
    gateway.mode = "music"
    assert_error("compatible_tv_video_not_active", lambda: controller.operate(
        authority, origin="https://panel.test", csrf="csrf-current", body=operation(state, request_id="request-0002")))
    assert not any(call[0] == "POST" for call in gateway.calls)


def test_media_context_is_bound_to_existing_panel_session(setup_controller, authority):
    controller, gateway, _ = setup_controller
    state = controller.state(authority)
    replaced = PanelAuthority(True, True, "csrf-current", "https://panel.test", "panel-session-b")
    assert_error("panel_session_changed", lambda: controller.operate(
        replaced, origin="https://panel.test", csrf="csrf-current", body=operation(state)))
    assert not any(call[0] == "POST" for call in gateway.calls)


@pytest.mark.parametrize("value", [-1, math.inf, math.nan, 700000, "12", None, True])
def test_malformed_or_oversized_seek_never_mutates(setup_controller, authority, value):
    controller, gateway, _ = setup_controller
    state = controller.state(authority)
    assert_error("position_out_of_range", lambda: controller.operate(
        authority, origin="https://panel.test", csrf="csrf-current",
        body=operation(state, "seek", position_seconds=value)))
    assert not any(call[0] == "POST" for call in gateway.calls)


def test_idempotent_retry_only_posts_once(setup_controller, authority):
    controller, gateway, audits = setup_controller
    state = controller.state(authority)
    body = operation(state)
    first = controller.operate(authority, origin="https://panel.test", csrf="csrf-current", body=body)
    second = controller.operate(authority, origin="https://panel.test", csrf="csrf-current", body=body)
    assert first == second
    assert len([call for call in gateway.calls if call[0] == "POST"]) == 1
    assert audits[-1]["outcome"] == "duplicate"


@pytest.mark.parametrize("active,live,duration,seekable", [
    (False, False, 3600.0, True), (True, True, 3600.0, True),
    (True, False, None, True), (True, False, 3600.0, False),
])
def test_no_seek_when_idle_live_unknown_or_unseekable(setup_controller, authority, active, live, duration, seekable):
    controller, gateway, _ = setup_controller
    gateway.active, gateway.live, gateway.duration, gateway.seekable = active, live, duration, seekable
    state = controller.state(authority)
    if not active:
        assert state["media_context"] is None
        return
    assert not state["seekable"]
    assert_error("seek_not_available", lambda: controller.operate(
        authority, origin="https://panel.test", csrf="csrf-current",
        body=operation(state, "seek", position_seconds=30)))
    assert not any(call[0] == "POST" for call in gateway.calls)


def test_seek_is_bounded_and_independently_read_back(setup_controller, authority):
    controller, gateway, audits = setup_controller
    state = controller.state(authority)
    result = controller.operate(authority, origin="https://panel.test", csrf="csrf-current",
                                body=operation(state, "seek", position_seconds=3599.25))
    assert result["position_seconds"] == 3599.25
    post_index = next(i for i, call in enumerate(gateway.calls) if call[0] == "POST")
    assert gateway.calls[post_index + 1][0:2] == ("GET", TV_STATUS_PATH)
    assert gateway.calls[post_index + 2][0:2] == ("GET", TV_REMOTE_STATUS_PATH)
    assert audits[-1]["outcome"] == "confirmed"


@pytest.mark.parametrize("action,direction", [("back", -1), ("forward", 1)])
def test_skip_semantics_are_independently_confirmed(setup_controller, authority, action, direction):
    controller, gateway, _ = setup_controller
    before = gateway.position
    state = controller.state(authority)
    result = controller.operate(authority, origin="https://panel.test", csrf="csrf-current",
                                body=operation(state, action, "request-skip-" + action))
    assert (result["position_seconds"] - before) * direction > 0


def test_independent_postcondition_failure_is_not_cached(setup_controller, authority):
    controller, gateway, _ = setup_controller
    state = controller.state(authority)
    original = gateway.post
    gateway.post = lambda path, body: {"accepted": True}
    assert_error("independent_postcondition_failed", lambda: controller.operate(
        authority, origin="https://panel.test", csrf="csrf-current", body=operation(state)))
    gateway.post = original
    controller.operate(authority, origin="https://panel.test", csrf="csrf-current", body=operation(state))
    assert len([call for call in gateway.calls if call[0] == "POST"]) == 1
