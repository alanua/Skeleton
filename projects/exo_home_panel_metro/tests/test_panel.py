import json
import re
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PanelContractTests(unittest.TestCase):
    def test_portrait_common_axis_and_responsive_layout(self):
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("max-width: 768px", css)
        self.assertIn("min-height: 1024px", css)
        self.assertIn("@media (max-width: 560px)", css)
        self.assertGreaterEqual(html.count("common-axis"), 3)
        self.assertNotRegex(css, r"display\s*:\s*grid")
        self.assertNotRegex(css, r"(^|[;{])\s*gap\s*:")
        self.assertNotIn("var(--", css)

    def test_classic_es5_and_forbidden_browser_features(self):
        source = "\n".join((ROOT / name).read_text(encoding="utf-8") for name in ("read-model.js", "app.js"))
        forbidden = [r"\bconst\b", r"\blet\b", r"=>", r"\bclass\s+\w", r"`", r"\bfetch\s*\(", r"\binert\b"]
        for pattern in forbidden:
            self.assertNotRegex(source, pattern)
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('type="module"', html)

    def test_required_controls_and_demo_disclosure(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        app = (ROOT / "app.js").read_text(encoding="utf-8")
        for marker in ("theme-toggle", "widgets-toggle", "light-power", "brightness", "data-preset", "data-menu"):
            self.assertIn(marker, html)
        self.assertIn("SYNTHETIC DEMO", html)
        self.assertIn("controls do not contact devices", html)
        self.assertIn("presets[i].disabled = !state.light.available", app)
        self.assertIn("button.disabled = !remote.available", app)

    def test_state_transitions_staleness_and_optional_printer(self):
        script = r"""
var fs = require('fs');
var vm = require('vm');
var context = {};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
var m = context.ExoPanelModel;
var now = 1000000;
var light = {available: true, power: false, brightness: 0};
var unavailable = {available: false, power: false, brightness: 0};
process.stdout.write(JSON.stringify({
  exactlyTen: m.isStale(now - m.STALE_AFTER_MS, now),
  overTen: m.isStale(now - m.STALE_AFTER_MS - 1, now),
  focus: m.applyPreset(light, 'focus'),
  unavailable: m.setPower(unavailable, true),
  fixture: m.makeFixture(now)
}));
"""
        result = subprocess.run(
            ["node", "-e", script, str(ROOT / "read-model.js")],
            check=True,
            capture_output=True,
            text=True,
        )
        data = json.loads(result.stdout)
        self.assertFalse(data["exactlyTen"])
        self.assertTrue(data["overTen"])
        self.assertEqual(data["focus"]["brightness"], 90)
        self.assertTrue(data["focus"]["power"])
        self.assertFalse(data["unavailable"]["power"])
        self.assertTrue(data["fixture"]["printer"]["present"])
        self.assertIsNone(data["fixture"]["remotes"][1]["temperatureC"])


if __name__ == "__main__":
    unittest.main()
