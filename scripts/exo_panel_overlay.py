#!/usr/bin/env python3
"""Guarded, offline source transformer for the existing EXO panel."""

import argparse
import hashlib
import json
import os
from pathlib import Path

SCHEMA = "skeleton.exo_panel_overlay.v1"
BEGIN = b"<!-- EXO_APPEARANCE_OVERLAY_BEGIN:"
END = b"<!-- EXO_APPEARANCE_OVERLAY_END:"


class OverlayError(Exception):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _safe_relative(name):
    value = Path(name)
    if value.is_absolute() or ".." in value.parts or len(value.parts) != 1:
        raise OverlayError("output names must be plain file names")
    return value


def _load(path):
    return Path(path).read_bytes()


def _marked(label, content):
    if not content.endswith(b"\n"):
        content += b"\n"
    return (BEGIN + label.encode("ascii") + b" -->\n" + content + END +
            label.encode("ascii") + b" -->\n")


def _apply(data, operations, fragments_root, target):
    for operation in operations:
        if operation.get("target") != target:
            continue
        label = operation.get("id", "")
        if not label or not all(c.isalnum() or c in "-_" for c in label):
            raise OverlayError("operation id must be ASCII alphanumeric, dash, or underscore")
        anchor = operation.get("anchor", "").encode("utf-8")
        if not anchor or data.count(anchor) != 1:
            raise OverlayError("anchor for %s must occur exactly once" % label)
        fragment_path = (fragments_root / operation.get("fragment", "")).resolve()
        if fragments_root != fragment_path.parent or not fragment_path.is_file():
            raise OverlayError("fragment for %s escapes the reviewed fragment directory" % label)
        block = _marked(label, fragment_path.read_bytes())
        position = operation.get("position")
        if position == "before":
            data = data.replace(anchor, block + anchor, 1)
        elif position == "after":
            data = data.replace(anchor, anchor + block, 1)
        else:
            raise OverlayError("position for %s must be before or after" % label)
    return data


def remove_overlay(data):
    """Remove all complete overlay blocks; reject malformed marker pairs."""
    while BEGIN in data or END in data:
        start = data.find(BEGIN)
        if start < 0:
            raise OverlayError("orphan overlay end marker")
        label_end = data.find(b" -->\n", start)
        if label_end < 0:
            raise OverlayError("malformed overlay begin marker")
        label = data[start + len(BEGIN):label_end]
        end_marker = END + label + b" -->\n"
        finish = data.find(end_marker, label_end + 5)
        if finish < 0:
            raise OverlayError("missing overlay end marker")
        data = data[:start] + data[finish + len(end_marker):]
    return data


def transform(manifest_path, staging_dir, remove=False):
    manifest_path = Path(manifest_path).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != SCHEMA:
        raise OverlayError("unsupported manifest schema")
    staging = Path(staging_dir).resolve()
    if not staging.is_dir() or staging.is_symlink() or any(staging.iterdir()):
        raise OverlayError("staging directory must exist, be empty, and not be a symlink")
    fragments_root = (manifest_path.parent / manifest.get("fragments_dir", "")).resolve()
    if not fragments_root.is_dir():
        raise OverlayError("reviewed fragment directory is missing")
    inputs = manifest.get("inputs")
    operations = manifest.get("operations")
    if not isinstance(inputs, list) or len(inputs) != 2 or not isinstance(operations, list):
        raise OverlayError("manifest requires exactly two inputs and an operations list")
    seen = set()
    prepared = []
    for item in inputs:
        target = item.get("target")
        if target not in ("panel", "server_final_response") or target in seen:
            raise OverlayError("inputs must uniquely name panel and server_final_response")
        seen.add(target)
        source = Path(item.get("source", "")).resolve()
        output = staging / _safe_relative(item.get("output", ""))
        if staging == source.parent or staging in source.parents or source.is_symlink():
            raise OverlayError("source must be a regular file outside staging")
        original = _load(source)
        if digest(original) != item.get("sha256"):
            raise OverlayError("source hash mismatch for %s" % target)
        if remove:
            changed = remove_overlay(original)
        else:
            if BEGIN in original or END in original:
                raise OverlayError("duplicate or malformed overlay markers in %s" % target)
            if not any(operation.get("target") == target for operation in operations):
                raise OverlayError("no reviewed operation for %s" % target)
            changed = _apply(original, operations, fragments_root, target)
        prepared.append((target, output, changed))
    if seen != set(("panel", "server_final_response")):
        raise OverlayError("both reviewed inputs are required")
    results = []
    for target, output, changed in prepared:
        output.write_bytes(changed)
        results.append({"target": target, "output": str(output), "sha256": digest(changed)})
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--staging-dir", required=True)
    parser.add_argument("--remove", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps({"outputs": transform(args.manifest, args.staging_dir, args.remove)}, indent=2))
    except (OSError, ValueError, OverlayError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
