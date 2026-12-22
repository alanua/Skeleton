#!/usr/bin/env python3
"""Deterministically compose the EXO Metro v0.6.0 private staging candidate."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MARKER = 'data-skeleton-release="exo-metro-v0.6.0"'


class CompositionError(ValueError):
    pass


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked_utf8(path: Path, expected: str) -> str:
    raw = path.read_bytes()
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or digest(raw) != expected:
        raise CompositionError("SHA-256 mismatch for %s" % path.name)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CompositionError("%s is not UTF-8" % path.name) from error


def once(source: str, anchor: str, replacement: str, name: str) -> str:
    count = source.count(anchor)
    if not anchor or count != 1:
        raise CompositionError("anchor %s must occur exactly once (found %d)" % (name, count))
    return source.replace(anchor, replacement, 1)


def same_origin_path(value: object, name: str) -> str:
    if (not isinstance(value, str) or not re.fullmatch(r"/[A-Za-z0-9._~!$&'()*+,;=:@%/-]+", value)
            or value.startswith("//") or "://" in value):
        raise CompositionError("%s must be a same-origin absolute path" % name)
    return value


def load_exact(path: Path, keys: set[str], name: str) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or set(value) != keys:
        raise CompositionError("%s fields do not match the release contract" % name)
    return value


def asset(manifest: dict, key: str) -> str:
    item = manifest["assets"][key]
    return checked_utf8(ROOT / item["path"], item["sha256"])


def validate_mapping(mapping: dict, panel: str, server: str) -> None:
    required = {"schema", "panel_sha256", "server_sha256", "anchors", "alarm", "session", "calendar", "ha"}
    if set(mapping) != required or mapping["schema"] != "skeleton.exo_panel.private_mappings.v1":
        raise CompositionError("private mapping fields/schema do not match")
    anchors = mapping["anchors"]
    expected_anchors = {"head_close", "body_close", "after_third_preset", "options_button", "course_route", "course_status_after", "footer_html", "footer_script", "server_session_route", "server_calendar_route", "server_alarm_route", "ha_configuration_automation"}
    if not isinstance(anchors, dict) or set(anchors) != expected_anchors:
        raise CompositionError("private anchor fields do not match")
    for key in ("head_close", "body_close", "after_third_preset", "options_button", "course_route", "course_status_after", "footer_html", "footer_script"):
        if panel.count(anchors[key]) != 1:
            raise CompositionError("panel anchor %s must occur exactly once" % key)
    for key in ("server_session_route", "server_calendar_route", "server_alarm_route"):
        if server.count(anchors[key]) != 1:
            raise CompositionError("protected server anchor %s must occur exactly once" % key)
    if 'data-route-key="courses"' not in anchors["course_route"]:
        raise CompositionError("course route anchor is not the existing courses route")
    if "Опції" not in anchors["options_button"]:
        raise CompositionError("options anchor does not identify Опції")
    if anchors["ha_configuration_automation"] != "automation: !include automations.yaml":
        raise CompositionError("existing HA automation include format mismatch")
    if mapping["ha"] != {"automation_include_format": "list", "timezone": "Europe/Berlin"}:
        raise CompositionError("HA must use the existing list include and Europe/Berlin")
    if mapping["session"].get("transport") != "http":
        raise CompositionError("this candidate is bounded to the confirmed HTTP deployment")
    for group, fields in (("alarm", ("read_path", "write_path")), ("session", ("renew_path",)), ("calendar", ("read_path",))):
        for field in fields:
            same_origin_path(mapping[group].get(field), "%s.%s" % (group, field))
    for field in ("label", "boolean_entity", "desk_light_entity"):
        value = mapping["alarm"].get(field)
        if not isinstance(value, str) or not value or value.startswith("REPLACE_"):
            raise CompositionError("registry-confirmed alarm.%s is required" % field)
    if re.search(r"[<>&]", mapping["alarm"]["label"]):
        raise CompositionError("alarm.label must be plain registry text")
    if not mapping["alarm"]["boolean_entity"].startswith("input_boolean.") or not mapping["alarm"]["desk_light_entity"].startswith("light."):
        raise CompositionError("unsupported Home Assistant entity mapping")


def compose_panel(panel: str, manifest: dict, mapping: dict) -> tuple[str, list[dict]]:
    a, hashes = mapping["anchors"], []
    def record(name: str, value: str) -> str:
        hashes.append({"step": name, "sha256": digest(value.encode("utf-8"))})
        return value
    stable = asset(manifest, "stable_state")
    panel = once(panel, a["body_close"], '<script data-skeleton-integration="exo-stable-state-v1">\n' + stable + "\n</script>\n" + a["body_close"], "body_close/stable")
    record("stable_state", panel)
    label = mapping["alarm"]["label"]
    button = ('\n<button id="exo-desk-alarm" class="desk-preset exo-alarm" type="button" aria-pressed="false" '
              'data-skeleton-integration="exo-desk-alarm-v1"><span id="exo-desk-alarm-label">' + label +
              '</span><span id="exo-desk-alarm-status" class="exo-alarm-status">Стан недоступний</span></button>')
    panel = once(panel, a["after_third_preset"], a["after_third_preset"] + button, "after_third_preset")
    panel = once(panel, a["options_button"], a["options_button"].replace("Опції", "Режими"), "options_button")
    alarm_js = asset(manifest, "alarm_js").replace("'/operations/exo-desk-alarm'", json.dumps(mapping["alarm"]["read_path"]))
    if mapping["alarm"]["read_path"] != mapping["alarm"]["write_path"]:
        alarm_js = alarm_js.replace("request('PUT', {desired: desired}", "request('PUT', {desired: desired}")
        alarm_js = alarm_js.replace("function request(method, body, done)", "function request(method, body, done)")
        alarm_js = alarm_js.replace("xhr.open(method, endpoint, true);", "xhr.open(method, method === 'PUT' ? " + json.dumps(mapping["alarm"]["write_path"]) + " : endpoint, true);")
    alarm_js = alarm_js.replace("var busy = false;", "var busy = false;\n  document.getElementById('exo-desk-alarm-label').textContent = " + json.dumps(label) + ";")
    panel = once(panel, a["head_close"], "<style data-skeleton-integration=\"exo-desk-alarm-v1\">\n" + asset(manifest, "alarm_css") + "\n</style>\n" + a["head_close"], "head_close/alarm")
    panel = once(panel, a["body_close"], "<script data-skeleton-integration=\"exo-desk-alarm-v1\">\n" + alarm_js + "\n</script>\n" + a["body_close"], "body_close/alarm")
    record("alarm_modes", panel)
    renew = '(function(w){"use strict";function r(){var x=new XMLHttpRequest();x.open("POST",' + json.dumps(mapping["session"]["renew_path"]) + ',true);x.withCredentials=true;x.setRequestHeader("Accept","application/json");x.onreadystatechange=function(){if(x.readyState===4){w.setTimeout(r,x.status===200?60000:30000);}};x.onerror=function(){w.setTimeout(r,30000);};x.send(null);}w.setTimeout(r,1000);}(window));'
    panel = once(panel, a["body_close"], '<script data-skeleton-integration="exo-session-http-renew-v1">\n' + renew + "\n</script>\n" + a["body_close"], "body_close/session")
    record("session_renewal", panel)
    course = asset(manifest, "course_js").replace('"/api/exo/metro/course-routine"', json.dumps(mapping["calendar"]["read_path"]))
    status = '<span id="course-calendar-status" class="calendar-status" role="status" style="display:block;min-height:1.2em;visibility:hidden"></span>\n'
    panel = once(panel, a["course_status_after"], a["course_status_after"] + status, "course_status_after")
    panel = once(panel, a["body_close"], '<script data-skeleton-integration="exo-course-vacation-gate-v1">\n' + course + "\n</script>\n" + a["body_close"], "body_close/course")
    record("course_vacation", panel)
    panel = once(panel, a["head_close"], '<style data-skeleton-integration="exo-panel-mode-slider-polish-v1">\n' + asset(manifest, "polish_css") + "\n</style>\n" + a["head_close"], "head_close/polish")
    panel = once(panel, a["body_close"], '<script data-skeleton-integration="exo-panel-mode-slider-polish-v1">\n' + asset(manifest, "polish_js") + "\n</script>\n" + a["body_close"], "body_close/polish")
    record("panel_polish", panel)
    if panel.count("exo-footer-signature") != 2:
        raise CompositionError("footer id must occur once in HTML and once in its updater")
    footer = once(a["footer_html"], "Metro", "Metro v0.6.0", "footer HTML label")
    updater = once(a["footer_script"], "Metro", "Metro v0.6.0", "footer polling label")
    panel = once(panel, a["footer_html"], footer, "footer_html")
    panel = once(panel, a["footer_script"], updater, "footer_script")
    panel = once(panel, a["body_close"], '<meta ' + MARKER + '>\n' + a["body_close"], "body_close/version")
    record("version_marker", panel)
    return panel, hashes


def ha_automations(mapping: dict) -> str:
    boolean, light = mapping["alarm"]["boolean_entity"], mapping["alarm"]["desk_light_entity"]
    return """- id: exo_desk_weekday_alarm_on_0730_v060
  alias: \"EXO desk weekday alarm: on at 07:30\"
  mode: single
  triggers:
    - trigger: time
      at: \"07:30:00\"
  conditions:
    - condition: time
      weekday: [mon, tue, wed, thu, fri]
    - condition: state
      entity_id: %s
      state: \"on\"
  actions:
    - action: light.turn_on
      target:
        entity_id: %s
      data:
        brightness_pct: 100
- id: exo_desk_weekday_alarm_off_0800_v060
  alias: \"EXO desk weekday alarm: off at 08:00\"
  mode: single
  triggers:
    - trigger: time
      at: \"08:00:00\"
  conditions:
    - condition: time
      weekday: [mon, tue, wed, thu, fri]
    - condition: state
      entity_id: %s
      state: \"on\"
  actions:
    - action: light.turn_off
      target:
        entity_id: %s
""" % (boolean, light, boolean, light)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=ROOT / "releases/exo-panel-v0.6.0/release-manifest.json")
    parser.add_argument("--mappings", type=Path, required=True)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    if args.rollback:
        receipt_path = args.output / "composition-receipt.json"
        if args.output.exists():
            try:
                receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise CompositionError("refusing rollback without a valid composition receipt") from error
            expected = set(receipt.get("outputs", {})) | {"composition-receipt.json"}
            present = {item.name for item in args.output.iterdir()}
            if (receipt.get("schema") != "skeleton.exo_panel.composition_receipt.v1"
                    or receipt.get("version") != "0.6.0" or present != expected):
                raise CompositionError("refusing rollback of a non-exact stage directory")
            shutil.rmtree(args.output)
        return 0
    manifest = load_exact(args.manifest, {"schema", "version", "stage_only", "source_refs", "composition_order", "assets", "outputs", "credentials", "rollback"}, "release manifest")
    if manifest["version"] != "0.6.0" or manifest["composition_order"] != ["stable_state", "alarm_modes", "session_renewal", "course_vacation", "panel_polish", "version_marker"]:
        raise CompositionError("unsupported release manifest")
    mapping = json.loads(args.mappings.read_text(encoding="utf-8"))
    panel = checked_utf8(args.panel, mapping.get("panel_sha256", ""))
    server = checked_utf8(args.server, mapping.get("server_sha256", ""))
    validate_mapping(mapping, panel, server)
    composed, steps = compose_panel(panel, manifest, mapping)
    controls = {"schema": "skeleton.exo_panel.control_bindings.v1", "alarm": mapping["alarm"], "session": mapping["session"], "calendar": mapping["calendar"], "durable_grant": False}
    artifacts = {"panel.html": composed.encode(), "server.source": server.encode(), "ha-automations.yaml": ha_automations(mapping).encode(), "control-bindings.json": (json.dumps(controls, indent=2, sort_keys=True) + "\n").encode()}
    receipt = {"schema": "skeleton.exo_panel.composition_receipt.v1", "version": "0.6.0", "source": {"panel_sha256": mapping["panel_sha256"], "server_sha256": mapping["server_sha256"]}, "steps": steps, "outputs": {name: digest(data) for name, data in sorted(artifacts.items())}, "private_source_published": False, "deployed": False}
    receipt_bytes = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
    if args.output.exists():
        expected_names = set(artifacts) | {"composition-receipt.json"}
        if ({item.name for item in args.output.iterdir()} == expected_names
                and all((args.output / name).read_bytes() == data for name, data in artifacts.items())
                and (args.output / "composition-receipt.json").read_bytes() == receipt_bytes):
            print(json.dumps({"status": "unchanged", "version": "0.6.0", "output": str(args.output)}))
            return 0
        raise CompositionError("stage output exists with different or extra content")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".exo-v060-", dir=str(args.output.parent.resolve())))
    try:
        for name, data in artifacts.items():
            (temporary / name).write_bytes(data)
        (temporary / "composition-receipt.json").write_bytes(receipt_bytes)
        os.replace(str(temporary), str(args.output))
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    print(json.dumps({"status": "staged", "version": "0.6.0", "output": str(args.output)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
