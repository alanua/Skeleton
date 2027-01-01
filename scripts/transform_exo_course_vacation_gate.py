#!/usr/bin/env python3
"""Hash- and anchor-guarded offline transform of the private served panel."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


MARKER = 'data-skeleton-integration="exo-course-vacation-gate-v1"'


def transform(source: str, *, route_anchor: str, status_anchor: str, script_anchor: str, javascript: str) -> str:
    if MARKER in source:
        if source.count(MARKER) != 1:
            raise ValueError("integration marker must be unique")
        return source
    for name, anchor in (("route", route_anchor), ("status", status_anchor), ("script", script_anchor)):
        if not anchor or source.count(anchor) != 1:
            raise ValueError("%s anchor must occur exactly once" % name)
    if 'data-route-key="courses"' not in route_anchor:
        raise ValueError("route anchor must identify the existing courses routine")
    status = ('<span id="course-calendar-status" class="calendar-status" role="status" '
              'style="display:block;min-height:1.2em;visibility:hidden"></span>\n')
    block = '<script ' + MARKER + '>\n' + javascript + '\n</script>\n'
    result = source.replace(status_anchor, status_anchor + status, 1)
    return result.replace(script_anchor, block + script_anchor, 1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    required = {"source", "output", "sha256", "route_anchor", "status_anchor", "script_anchor", "javascript"}
    if set(manifest) != required:
        parser.error("manifest fields must be exact")
    source_path, output_path = Path(manifest["source"]), Path(manifest["output"])
    if source_path.resolve() == output_path.resolve():
        parser.error("source and output must differ")
    raw = source_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != str(manifest["sha256"]).lower():
        parser.error("source SHA-256 does not match approved input")
    try:
        result = transform(raw.decode("utf-8"), route_anchor=manifest["route_anchor"],
                           status_anchor=manifest["status_anchor"], script_anchor=manifest["script_anchor"],
                           javascript=Path(manifest["javascript"]).read_text(encoding="utf-8"))
    except ValueError as exc:
        parser.error(str(exc))
    output_path.write_text(result, encoding="utf-8")
    print(json.dumps({"status": "staged", "private_source_published": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
