from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MAIN_ACTIVITY = ROOT / "android/home/app/src/main/java/com/skeleton/home/MainActivity.kt"


def _source() -> str:
    return MAIN_ACTIVITY.read_text(encoding="utf-8")


def test_games_selector_maps_to_games_backend_mode() -> None:
    text = _source()
    assert '"games"->"games"' in text
    assert '"mpv"->"video"' in text
    assert '"kiosk"->"youtube"' in text
    assert '"tv"->"tv"' in text
    # Unknown modes are neutral: no backend mode, no POST.
    assert "else->null" in text
    assert "val sm=homeBackendMode(target);if(sm!=null&&target!=mode)" in text
    # The old collapse-to-video dispatch is gone.
    assert 'else->"video"' not in text


def test_games_never_renders_video_remote() -> None:
    text = _source()
    assert '"games"->3' in text
    assert '"mpv"->1' in text
    assert "PersistentTabSlot(panel==3){GamesModeCard()}" in text
    assert "PersistentTabSlot(panel==1){VideoRemoteCard(" in text
    assert "Games reuses the video surface" not in text


def test_unknown_mode_is_neutral_not_video() -> None:
    text = _source()
    panel = text.split("internal fun homeRemotePanel", 1)[1].split("}", 1)[0]
    assert "else->-1" in panel
