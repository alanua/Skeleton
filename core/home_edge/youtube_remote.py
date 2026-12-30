"""Source-only remote policy; this module never sends input or accesses a device.

The canonical runtime policy is unavailable in this checkout. These conservative
rules describe the browse-control fix without inventing a playback executor.
Observations must come from the caller's trusted, current UI inspection.
"""

from dataclasses import dataclass
from enum import Enum


class Context(str, Enum):
    BROWSE = "browse"
    BROWSE_CONTROLS = "browse_controls"
    GRID = "grid"
    WATCH = "watch"
    DIALOG = "dialog"
    ACCOUNT = "account"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Focus:
    role: str = ""
    visible: bool = False
    focused: bool = False
    is_tile: bool = False
    enabled: bool = True


@dataclass(frozen=True)
class KeyIntent:
    """An intent for an existing trusted keyboard path, never a DOM click."""

    key: str
    trusted: bool = True


def classify_context(surface: Context, focus: Focus) -> Context:
    # Never let an underlying browse button override a modal or watch surface.
    if surface not in (Context.BROWSE, Context.GRID, Context.BROWSE_CONTROLS):
        return surface if isinstance(surface, Context) else Context.UNKNOWN
    if not (focus.visible and focus.focused):
        return Context.BROWSE
    if focus.is_tile:
        return Context.GRID
    if focus.role == "button":
        return Context.BROWSE_CONTROLS
    return Context.BROWSE


def route_action(surface: Context, focus: Focus, action: str) -> KeyIntent | None:
    """Fail closed for unsupported actions; return only navigation key intents.

    Account and unknown surfaces have no input authorization. Watch and dialog
    allow navigation/escape only; their activation needs the canonical policy.
    Playback shortcuts are deliberately outside this minimal policy.
    """
    context = classify_context(surface, focus)
    if context in (Context.ACCOUNT, Context.UNKNOWN):
        return None
    keys = {
        "UP": "ArrowUp", "DOWN": "ArrowDown",
        "LEFT": "ArrowLeft", "RIGHT": "ArrowRight", "BACK": "Escape",
    }
    if action in keys:
        return KeyIntent(keys[action])
    if (
        action == "OK"
        and context in (Context.BROWSE_CONTROLS, Context.GRID)
        and focus.enabled
    ):
        return KeyIntent("Enter")
    return None
