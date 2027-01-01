import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("composer", ROOT / "scripts/compose_exo_panel_v060.py")
composer = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(composer)


PANEL = """<!doctype html><html><head></head><body>
<button class="desk-preset">A</button><button class="desk-preset">B</button><button class="desk-preset">C</button>
<button id="options">Опції</button><div data-route-key="courses">Courses</div><div id="course-after"></div>
<footer id="exo-footer-signature">Metro 00:00</footer>
<script id="footer-timer">document.getElementById('exo-footer-signature').textContent='Metro '+Date.now();</script>
</body></html>"""
SERVER = """PROTECTED_SESSION_RENEW\nAUTHENTICATED_CALENDAR_READ\nPROTECTED_ALARM_OPERATION\n"""


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def mapping():
    return {
        "schema": "skeleton.exo_panel.private_mappings.v1",
        "panel_sha256": sha(PANEL), "server_sha256": sha(SERVER),
        "anchors": {
            "head_close": "</head>", "body_close": "</body>",
            "after_third_preset": '<button class="desk-preset">C</button>',
            "options_button": '<button id="options">Опції</button>',
            "course_route": '<div data-route-key="courses">Courses</div>',
            "course_status_after": '<div id="course-after"></div>',
            "footer_html": '<footer id="exo-footer-signature">Metro 00:00</footer>',
            "footer_script": "<script id=\"footer-timer\">document.getElementById('exo-footer-signature').textContent='Metro '+Date.now();</script>",
            "server_session_route": "PROTECTED_SESSION_RENEW",
            "server_calendar_route": "AUTHENTICATED_CALENDAR_READ",
            "server_alarm_route": "PROTECTED_ALARM_OPERATION",
            "ha_configuration_automation": "automation: !include automations.yaml",
        },
        "alarm": {"label": "Wecker", "boolean_entity": "input_boolean.desk_alarm", "desk_light_entity": "light.real_desk", "read_path": "/private/alarm", "write_path": "/private/alarm"},
        "session": {"renew_path": "/private/session/renew", "transport": "http"},
        "calendar": {"read_path": "/private/calendar/german"},
        "ha": {"automation_include_format": "list", "timezone": "Europe/Berlin"},
    }


class ComposerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((ROOT / "releases/exo-panel-v0.6.0/release-manifest.json").read_text())

    def test_combined_panel_is_stable_authoritative_and_single_versioned(self):
        value, steps = composer.compose_panel(PANEL, self.manifest, mapping())
        self.assertEqual([x["step"] for x in steps], self.manifest["composition_order"])
        self.assertEqual(value.count('class="desk-preset'), 4)
        self.assertEqual(value.count("exo-desk-alarm-v1\""), 3)
        self.assertEqual(value.count("Metro v0.6.0"), 2)
        self.assertNotIn("Metro v1.5", value)
        self.assertIn("Режими", value)
        self.assertIn("Invalid update readback", value)
        self.assertIn("always perform independent GET", value)
        self.assertIn('"/private/calendar/german"', value)
        self.assertIn("courseRoutineSuppressed", value)
        self.assertIn('"/private/session/renew"', value)
        self.assertEqual(value.count('exo-panel-mode-slider-polish-v1"'), 2)
        self.assertIn("exo:authoritative-light-state", value)
        self.assertIn("input[type=\"range\"]::-webkit-slider-thumb", value)
        self.assertNotIn("trusted-recover", value)
        self.assertNotIn("grant", value.lower())

    def test_validation_fails_closed_for_mapping_and_protected_routes(self):
        good = mapping()
        composer.validate_mapping(good, PANEL, SERVER)
        bad = mapping()
        bad["alarm"]["desk_light_entity"] = "light.desk_light"
        bad["anchors"]["server_alarm_route"] = "MISSING"
        with self.assertRaisesRegex(composer.CompositionError, "server anchor"):
            composer.validate_mapping(bad, PANEL, SERVER)
        bad = mapping()
        bad["anchors"]["ha_configuration_automation"] = "homeassistant:\n  packages: !include_dir_named packages"
        with self.assertRaisesRegex(composer.CompositionError, "include format"):
            composer.validate_mapping(bad, PANEL, SERVER)

    def test_ha_list_preserves_weekdays_and_exact_registry_entities(self):
        value = composer.ha_automations(mapping())
        self.assertEqual(value.count("weekday: [mon, tue, wed, thu, fri]"), 2)
        self.assertEqual(value.count("input_boolean.desk_alarm"), 2)
        self.assertEqual(value.count("light.real_desk"), 2)
        self.assertNotIn("package", value)

    def test_full_stage_is_idempotent_and_rollback_is_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            panel, server, maps = root / "panel.html", root / "server.py", root / "mapping.json"
            panel.write_text(PANEL); server.write_text(SERVER); maps.write_text(json.dumps(mapping()))
            output = root / "stage"
            argv = ["--mappings", str(maps), "--panel", str(panel), "--server", str(server), "--output", str(output)]
            import sys
            old = sys.argv
            try:
                sys.argv = ["composer"] + argv
                self.assertEqual(composer.main(), 0)
                first = (output / "composition-receipt.json").read_bytes()
                sys.argv = ["composer"] + argv
                self.assertEqual(composer.main(), 0)
                self.assertEqual(first, (output / "composition-receipt.json").read_bytes())
                sys.argv = ["composer", "--mappings", str(maps), "--panel", str(panel), "--server", str(server), "--output", str(output), "--rollback"]
                self.assertEqual(composer.main(), 0)
                self.assertFalse(output.exists())
                self.assertEqual(panel.read_text(), PANEL)
            finally:
                sys.argv = old


if __name__ == "__main__":
    unittest.main()
