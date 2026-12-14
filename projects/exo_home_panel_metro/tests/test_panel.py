import json
import re
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PanelContractTests(unittest.TestCase):
    def sources(self):
        return "\n".join((ROOT / name).read_text(encoding="utf-8") for name in ("read-model.js", "app.js"))

    def test_exact_inventory_and_portrait_legacy_layout(self):
        files = sorted(str(path.relative_to(ROOT)) for path in ROOT.rglob("*") if path.is_file() and "__pycache__" not in path.parts)
        self.assertEqual(files, ["README.md", "app.js", "index.html", "read-model.js", "styles.css", "tests/test_panel.py"])
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn("width: 768px", css)
        self.assertIn("min-height: 1024px", css)
        self.assertNotRegex(css, r"display\s*:\s*grid")
        self.assertNotRegex(css, r"(^|[;{])\s*gap\s*:")
        self.assertNotIn("var(--", css)

    def test_es5_xhr_and_home_screen_contract(self):
        source = self.sources()
        for pattern in (r"\bconst\b", r"\blet\b", r"=>", r"\bclass\s+\w", r"`", r"\bfetch\s*\("):
            self.assertNotRegex(source, pattern)
        self.assertIn("XMLHttpRequest", source)
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('apple-mobile-web-app-capable', html)
        self.assertIn('lang="uk"', html)
        self.assertNotIn('type="module"', html)

    def test_ukrainian_disclosure_controls_and_navigation(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        app = (ROOT / "app.js").read_text(encoding="utf-8")
        for marker in ("СИНТЕТИЧНІ ДАНІ", "жодні показники не є живими", "style-toggle", "theme-toggle", "widgets-toggle", "lights-on", "lights-off"):
            self.assertIn(marker, html)
        self.assertIn('querySelectorAll("[data-menu]")', app)
        self.assertIn("ontouchstart", app)
        self.assertIn("ontouchend", app)
        self.assertEqual(html.count('class="light-row"'), 0)  # rows come from the shared model

    def test_model_per_widget_freshness_three_lights_and_idle_printer(self):
        script = r"""
var fs = require('fs'); var vm = require('vm'); var context = {};
vm.createContext(context); vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
var m = context.ExoPanelModel; var now = 1000000; var fixture = m.makeFixture(now);
m.setAllLights(fixture.lights, true);
process.stdout.write(JSON.stringify({fixture: fixture, exact: m.isStale(now-m.STALE_AFTER_MS, now), over: m.isStale(now-m.STALE_AFTER_MS-1, now), label: m.ageLabel(now-120000, now)}));
"""
        result = subprocess.run(["node", "-e", script, str(ROOT / "read-model.js")], check=True, capture_output=True, text=True)
        data = json.loads(result.stdout)
        self.assertEqual(len(data["fixture"]["lights"]["items"]), 3)
        self.assertTrue(all(item["power"] for item in data["fixture"]["lights"]["items"]))
        self.assertFalse(data["fixture"]["printer"]["active"])
        self.assertFalse(data["exact"])
        self.assertTrue(data["over"])
        self.assertIn("2 хв", data["label"])
        observed = {data["fixture"][key]["observedAt"] for key in ("weather", "calendar", "transport", "news", "lights", "remotes")}
        self.assertEqual(len(observed), 1)

    def test_preferences_are_independent_and_no_credentials(self):
        source = self.sources()
        for key in ("exo-theme", "exo-style", "exo-widgets"):
            self.assertIn(key, source)
        self.assertNotRegex(source, re.compile(r"(api[_-]?key|password|bearer\s+)[=:]", re.I))
        self.assertIn("remote.temperatureC === null", source)
        self.assertIn("state.printer.present && state.printer.active", source)


if __name__ == "__main__":
    unittest.main()
