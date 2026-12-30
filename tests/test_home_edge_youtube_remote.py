"""Public-safe synthetic UI observations; no browser or device access."""

from dataclasses import replace

import pytest

from core.home_edge.youtube_remote import (
    Context, Focus, KeyIntent, classify_context, route_action,
)


CLOSE = Focus(role="button", visible=True, focused=True)


def test_focused_close_routes_ok_to_trusted_enter():
    assert classify_context(Context.BROWSE, CLOSE) == Context.BROWSE_CONTROLS
    assert route_action(Context.BROWSE, CLOSE, "OK") == KeyIntent("Enter", trusted=True)


@pytest.mark.parametrize("surface", [Context.BROWSE, Context.GRID, Context.BROWSE_CONTROLS])
@pytest.mark.parametrize("change", [
    {"visible": False}, {"focused": False}, {"role": "link"},
])
def test_hidden_unfocused_or_non_button_cannot_activate(surface, change):
    focus = replace(CLOSE, **change)
    assert classify_context(surface, focus) == Context.BROWSE
    assert route_action(surface, focus, "OK") is None


def test_disabled_control_cannot_activate():
    assert route_action(Context.BROWSE, replace(CLOSE, enabled=False), "OK") is None


def test_grid_tile_is_not_a_browse_control():
    tile = replace(CLOSE, is_tile=True)
    assert classify_context(Context.BROWSE, tile) == Context.GRID
    assert route_action(Context.BROWSE, tile, "OK") == KeyIntent("Enter")


@pytest.mark.parametrize("surface", [Context.WATCH, Context.DIALOG, Context.ACCOUNT, Context.UNKNOWN])
def test_protected_context_takes_precedence_over_browse_button(surface):
    assert classify_context(surface, CLOSE) == surface
    assert route_action(surface, CLOSE, "OK") is None


@pytest.mark.parametrize("surface", [Context.BROWSE, Context.GRID, Context.WATCH, Context.DIALOG])
@pytest.mark.parametrize("action,key", [
    ("UP", "ArrowUp"), ("DOWN", "ArrowDown"),
    ("LEFT", "ArrowLeft"), ("RIGHT", "ArrowRight"), ("BACK", "Escape"),
])
def test_navigation_and_back(surface, action, key):
    assert route_action(surface, CLOSE, action) == KeyIntent(key)


@pytest.mark.parametrize("surface", [Context.ACCOUNT, Context.UNKNOWN, "unrecognized"])
@pytest.mark.parametrize("action", ["UP", "DOWN", "LEFT", "RIGHT", "BACK", "OK"])
def test_account_and_unknown_fail_closed(surface, action):
    assert route_action(surface, CLOSE, action) is None


@pytest.mark.parametrize("action", [
    "PLAY", "PAUSE", "PLAY_PAUSE", "SEEK_FORWARD", "SEEK_BACKWARD",
    "NEXT", "PREVIOUS", "MUTE", "FULLSCREEN", "CLICK", "",
])
def test_browse_controls_block_playback_and_unsupported_actions(action):
    assert route_action(Context.BROWSE, CLOSE, action) is None
