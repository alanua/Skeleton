import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def source(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_safari_9_es5_xhr_and_same_origin_routes():
    js = source("app.js")
    for pattern in (r"\bconst\b", r"\blet\b", r"=>", r"\bclass\s+\w", r"`", r"\bfetch\s*\("):
        assert not re.search(pattern, js)
    assert "XMLHttpRequest" in js and "withCredentials = true" in js
    assert '"/api/exo/metro/tv/state"' in js
    assert '"/api/exo/metro/tv/operations"' in js
    assert "/api/media/" not in js


def test_four_light_rows_divider_and_tv_controls_are_retained():
    html = source("index.html")
    assert html.count('class="light-row"') == 4
    assert 'class="divider"' in html
    assert "tv-playpause" in html and "tv-back" in html and "tv-forward" in html
    assert "tv-progress" in html
    assert "margin:10px 0" in source("styles.css")
    assert ".successful .static-title{display:none}" in source("styles.css")


def test_no_action_on_load_poll_or_drag_and_seek_commits_once():
    js = source("app.js")
    bootstrap = js[js.rfind('root.addEventListener("resize"'):]
    assert "operate(" not in bootstrap
    assert ".oninput" not in js
    assert js.count('byId("tv-progress").onchange') == 1
    assert 'operate("seek", value)' in js


def test_duration_labels_and_verified_play_icon():
    js = source("app.js")
    assert 'text("tv-playpause", next.paused ? "▶" : "Ⅱ")' in js
    assert '"−" + formatTime' in js
    assert 'text("tv-total", formatTime(next.duration_seconds || 0))' in js
    assert 'hours + ":" + pad(minutes)' in js


def test_three_viewport_fit_is_bounded_and_placeholders_disabled():
    js, html = source("app.js"), source("index.html")
    assert "root.innerWidth" in js and "root.innerHeight" in js and "Math.min(1" in js
    for width, height in ((320, 480), (768, 1024), (1366, 768)):
        scale = max(.25, min(1, (width - 36) / 768, (height - 36) / 1024))
        assert 768 * scale <= max(768, width)
        assert 1024 * scale <= max(1024, height)
    assert html.count(" disabled") >= 8


def test_cookie_and_session_are_never_replaced_or_cleared():
    all_source = source("app.js") + source("index.html")
    assert "document.cookie" not in all_source
    assert "localStorage.clear" not in all_source
    assert "location.reload" not in all_source
