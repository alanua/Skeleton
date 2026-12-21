import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts.exo_panel_stable_migration import MigrationError, remove_migration, transform

ROOT = Path(__file__).parents[1]
FIXTURE = ROOT / "tests/fixtures/exo_panel_stable"
MANIFEST = FIXTURE / "manifest.json"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_guarded_transform_final_order_and_byte_exact_rollback(tmp_path):
    staged = tmp_path / "staged"
    staged.mkdir()
    results = transform(MANIFEST, staged)
    assert {item["target"] for item in results} == {"panel", "server_final_response"}
    panel = (staged / "panel.candidate.html").read_text()
    server = (staged / "server.candidate.py.txt").read_text()
    assert panel.index("EXO_EXISTING_PANEL_SCRIPT_END") < panel.index("exo-state-v1.js") < panel.index("exo-adapter-v1.js")
    assert server.index("legacy-final-css") < server.index("EXO_FINAL_RESPONSE_INJECTION_COMPLETE") < server.index("exo-stable-v1.css") < server.index("return response")
    compile(server, "server.candidate.py", "exec")
    assert remove_migration(panel.encode()) == (FIXTURE / "panel.html").read_bytes()
    assert remove_migration(server.encode()) == (FIXTURE / "server.py.txt").read_bytes()


def test_transform_rejects_hash_drift_duplicate_anchor_and_dirty_staging(tmp_path):
    manifest = json.loads(MANIFEST.read_text())
    manifest["inputs"][0]["sha256"] = "0" * 64
    manifest["fragments_dir"] = str((ROOT / "web/exo-stable-v1/fragments").resolve())
    manifest["inputs"][0]["source"] = str((FIXTURE / "panel.html").resolve())
    manifest["inputs"][1]["source"] = str((FIXTURE / "server.py.txt").resolve())
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(manifest))
    staging = tmp_path / "empty"
    staging.mkdir()
    with pytest.raises(MigrationError, match="hash mismatch"):
        transform(bad, staging)
    (staging / "occupied").write_text("no")
    with pytest.raises(MigrationError, match="must exist, be empty"):
        transform(MANIFEST, staging)
    duplicate = (FIXTURE / "panel.html").read_text().replace(
        "<!-- EXO_EXISTING_PANEL_SCRIPT_END -->",
        "<!-- EXO_EXISTING_PANEL_SCRIPT_END --><!-- EXO_EXISTING_PANEL_SCRIPT_END -->",
    )
    duplicate_path = tmp_path / "panel.html"
    duplicate_path.write_text(duplicate)
    manifest = json.loads(MANIFEST.read_text())
    manifest["fragments_dir"] = str((ROOT / "web/exo-stable-v1/fragments").resolve())
    manifest["inputs"][0]["source"] = str(duplicate_path)
    manifest["inputs"][0]["sha256"] = sha(duplicate_path)
    manifest["inputs"][1]["source"] = str((FIXTURE / "server.py.txt").resolve())
    bad.write_text(json.dumps(manifest))
    (staging / "occupied").unlink()
    with pytest.raises(MigrationError, match="must occur exactly once"):
        transform(bad, staging)


def test_assets_are_es5_scoped_and_layout_has_no_global_scaling_or_grid():
    state = (ROOT / "web/exo-stable-v1/exo-state-v1.js").read_text()
    adapter = (ROOT / "web/exo-stable-v1/exo-adapter-v1.js").read_text()
    css = (ROOT / "web/exo-stable-v1/exo-stable-v1.css").read_text()
    for source in (state, adapter):
        assert all(token not in source for token in ("=>", "const ", "let ", "`"))
        assert "MutationObserver" not in source
        assert "setInterval" not in source
    assert "display: grid" not in css
    assert "transform: scale" not in css
    assert "text-overflow: ellipsis" not in css
    assert "min-height: 44px" in css
    assert "font-size: 16px" in css
    assert all(size in (ROOT / "docs/EXO_PANEL_STABLE_LAYOUT_V1.md").read_text() for size in (
        "360x640", "390x844", "430x932", "768x1024", "1024x768"
    ))


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required for deterministic ES5 behavior test")
def test_31_second_poll_and_interaction_simulation():
    result = subprocess.run(
        ["node", "tests/js/exo_stable_state.test.js"], cwd=ROOT, text=True,
        capture_output=True, check=False, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "31 cycles" in result.stdout


def _playwright_available():
    if shutil.which("node") is None:
        return False
    result = subprocess.run(
        ["node", "-e", "require.resolve('playwright')"], cwd=ROOT,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )
    return result.returncode == 0


@pytest.mark.skipif(not _playwright_available(), reason="Playwright/Chromium is not installed; physical Safari remains a separate gate")
def test_browser_geometry_and_synthetic_screenshot_receipts(tmp_path):
    result = subprocess.run(
        ["node", "tests/js/exo_stable_geometry.browser.js", str(tmp_path)],
        cwd=ROOT, text=True, capture_output=True, check=False, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(list(tmp_path.glob("*.png"))) == 12


def test_synthetic_fixture_preserves_live_widget_contracts_and_weather_cells():
    panel = (FIXTURE / "panel.html").read_text()
    assert panel.count('data-light="') == 4
    assert panel.count('class="exo-hourly-cell"') == 5
    assert panel.count('class="exo-metric"') == 5
    for contract in ("session", "csrf", "weatherSource", "calendarSource", "transitSource", "newsSource", "tvSource", "printerHook"):
        assert contract in panel
    assert "existingAuthenticatedRequest" in panel
    assert "existingPrinterHook" in panel
    assert panel.count('class="effect-toggle"') == 4
