#!/usr/bin/env python3
"""Hash- and anchor-guarded staging transform for private EXO sources."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


PANEL_MARKER = 'data-skeleton-integration="exo-trusted-device-v1"'
SERVER_MARKER = "# skeleton-integration: exo-trusted-device-v1"


def _insert_once(source: str, anchor: str, addition: str, name: str) -> str:
    if not anchor or source.count(anchor) != 1:
        raise ValueError(f"anchor {name} must occur exactly once")
    return source.replace(anchor, addition + anchor, 1)


def transform_panel(source: str, anchor: str, javascript: str) -> str:
    if PANEL_MARKER in source:
        if source.count(PANEL_MARKER) != 1:
            raise ValueError("panel integration marker is not unique")
        return source
    block = '\n<script ' + PANEL_MARKER + '>\n' + javascript + '\n</script>\n'
    return _insert_once(source, anchor, block, "panel_body_close")


def transform_server(source: str, anchor: str, integration: str) -> str:
    if SERVER_MARKER in source:
        if source.count(SERVER_MARKER) != 1:
            raise ValueError("server integration marker is not unique")
        return source
    return _insert_once(source, anchor, "\n" + SERVER_MARKER + "\n" + integration + "\n", "server_route_anchor")


def _read_checked(path: Path, expected: str) -> str:
    raw = path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected.lower():
        raise ValueError(f"{path.name} SHA-256 does not match approved input")
    return raw.decode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--assets", type=Path, default=Path("config/exo_trusted_device"))
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if set(manifest) != {"panel", "server"}:
        parser.error("manifest must contain exactly panel and server")
    staged = []
    try:
        for kind in ("panel", "server"):
            item = manifest[kind]
            if set(item) != {"source", "output", "sha256", "anchor", "integration"}:
                raise ValueError(f"{kind} manifest fields are not exact")
            source, output = Path(item["source"]), Path(item["output"])
            if source.resolve() == output.resolve():
                raise ValueError(f"{kind} source and output must differ")
            text = _read_checked(source, item["sha256"])
            integration = Path(item["integration"]).read_text(encoding="utf-8")
            if kind == "panel":
                result = transform_panel(text, item["anchor"], integration)
            else:
                result = transform_server(text, item["anchor"], integration)
            staged.append((output, result))
    except (KeyError, TypeError) as error:
        parser.error("malformed manifest: " + str(error))
    except ValueError as error:
        parser.error(str(error))
    # No partial output when either input fails validation.
    for output, result in staged:
        output.write_text(result, encoding="utf-8")
    print(json.dumps({"status": "staged", "files": 2, "private_source_published": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
