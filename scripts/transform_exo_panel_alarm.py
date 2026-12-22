#!/usr/bin/env python3
"""Guarded offline transform for an operator-supplied private EXO panel file.

The private input and transformed output are never printed.  Every anchor must
occur exactly once, and the input must match the operator-approved SHA-256.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


MARKER = "data-skeleton-integration=\"exo-desk-alarm-v1\""
BUTTON = (
    '\n<button id="exo-desk-alarm" class="desk-preset exo-alarm" type="button" '
    'aria-pressed="false" data-skeleton-integration="exo-desk-alarm-v1">'
    'Будильник<span id="exo-desk-alarm-status" class="exo-alarm-status">Стан недоступний</span>'
    '</button>'
)


def transform(source: str, anchors: dict[str, str], css: str, javascript: str) -> str:
    required = ("after_third_preset", "options_button", "head_close", "body_close")
    if set(anchors) != set(required):
        raise ValueError("anchor file must contain exactly: " + ", ".join(required))
    if MARKER in source:
        if source.count(MARKER) != 1:
            raise ValueError("existing integration marker is not unique")
        return source
    for name in required:
        if not anchors[name] or source.count(anchors[name]) != 1:
            raise ValueError(f"anchor {name} must occur exactly once")
    if "Опції" not in anchors["options_button"]:
        raise ValueError("options_button anchor must identify the relevant Опції button")

    result = source.replace(
        anchors["after_third_preset"], anchors["after_third_preset"] + BUTTON, 1
    )
    renamed = anchors["options_button"].replace("Опції", "Режими")
    result = result.replace(anchors["options_button"], renamed, 1)
    result = result.replace(
        anchors["head_close"], "\n<style>\n" + css + "\n</style>\n" + anchors["head_close"], 1
    )
    result = result.replace(
        anchors["body_close"], "\n<script>\n" + javascript + "\n</script>\n" + anchors["body_close"], 1
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--anchors", type=Path, required=True)
    parser.add_argument("--assets", type=Path, default=Path("config/exo_desk_alarm"))
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("source and output must differ; installation is a separate atomic step")
    raw = args.source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != args.expected_sha256.lower():
        parser.error("private source SHA-256 does not match approved input")
    anchors = json.loads(args.anchors.read_text(encoding="utf-8"))
    if not isinstance(anchors, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in anchors.items()):
        parser.error("anchors must be a JSON string-to-string object")
    output = transform(
        raw.decode("utf-8"),
        anchors,
        (args.assets / "panel_alarm.css").read_text(encoding="utf-8"),
        (args.assets / "panel_alarm.js").read_text(encoding="utf-8"),
    )
    args.output.write_text(output, encoding="utf-8")
    print(json.dumps({"status": "transformed", "input_sha256": digest, "private_source_published": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
