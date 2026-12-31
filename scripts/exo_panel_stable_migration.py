#!/usr/bin/env python3
"""Fail-closed offline staging transform for the existing EXO panel."""

import argparse
import hashlib
import json
from pathlib import Path

SCHEMA = "skeleton.exo_panel_stable_migration.v1"
BEGIN = b"<!-- EXO_STABLE_V1_BEGIN:"
END = b"<!-- EXO_STABLE_V1_END:"
PY_BEGIN = b"# EXO_STABLE_V1_BEGIN:"
PY_END = b"# EXO_STABLE_V1_END:"
TARGETS = frozenset(("panel", "server_final_response"))


class MigrationError(Exception):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _plain_name(value):
    path = Path(value)
    if path.is_absolute() or len(path.parts) != 1 or ".." in path.parts:
        raise MigrationError("output names must be plain file names")
    return path


def _block(label, content, target):
    if not content.endswith(b"\n"):
        content += b"\n"
    encoded = label.encode("ascii")
    if target == "server_final_response":
        return PY_BEGIN + encoded + b"\n" + content + PY_END + encoded + b"\n"
    return BEGIN + encoded + b" -->\n" + content + END + encoded + b" -->\n"


def _apply(data, operations, fragments, target):
    count = 0
    for operation in operations:
        if operation.get("target") != target:
            continue
        label = operation.get("id", "")
        if not label or not all(char.isalnum() or char in "-_" for char in label):
            raise MigrationError("invalid operation id")
        anchor = operation.get("anchor", "").encode("utf-8")
        if not anchor or data.count(anchor) != 1:
            raise MigrationError("anchor for %s must occur exactly once" % label)
        fragment = (fragments / operation.get("fragment", "")).resolve()
        if fragment.parent != fragments or not fragment.is_file():
            raise MigrationError("fragment for %s escapes the reviewed directory" % label)
        marked = _block(label, fragment.read_bytes(), target)
        if operation.get("position") == "before":
            data = data.replace(anchor, marked + anchor, 1)
        elif operation.get("position") == "after":
            data = data.replace(anchor, anchor + marked, 1)
        else:
            raise MigrationError("operation position must be before or after")
        count += 1
    if count == 0:
        raise MigrationError("no reviewed operation for %s" % target)
    return data


def remove_migration(data):
    while BEGIN in data or END in data or PY_BEGIN in data or PY_END in data:
        python_marker = PY_BEGIN in data and (BEGIN not in data or data.find(PY_BEGIN) < data.find(BEGIN))
        begin, end, suffix = (PY_BEGIN, PY_END, b"\n") if python_marker else (BEGIN, END, b" -->\n")
        start = data.find(begin)
        if start < 0:
            raise MigrationError("orphan migration end marker")
        label_end = data.find(suffix, start)
        if label_end < 0:
            raise MigrationError("malformed migration begin marker")
        label = data[start + len(begin):label_end]
        marker = end + label + suffix
        finish = data.find(marker, label_end + len(suffix))
        if finish < 0:
            raise MigrationError("missing migration end marker")
        data = data[:start] + data[finish + len(marker):]
    return data


def transform(manifest_path, staging_dir, remove=False):
    manifest_path = Path(manifest_path).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != SCHEMA:
        raise MigrationError("unsupported manifest schema")
    staging = Path(staging_dir).resolve()
    if not staging.is_dir() or staging.is_symlink() or any(staging.iterdir()):
        raise MigrationError("staging directory must exist, be empty, and not be a symlink")
    fragments = (manifest_path.parent / manifest.get("fragments_dir", "")).resolve()
    if not fragments.is_dir():
        raise MigrationError("reviewed fragment directory is missing")
    inputs, operations = manifest.get("inputs"), manifest.get("operations")
    if not isinstance(inputs, list) or len(inputs) != 2 or not isinstance(operations, list):
        raise MigrationError("manifest requires exactly two inputs and an operations list")
    prepared, seen = [], set()
    for item in inputs:
        target = item.get("target")
        if target not in TARGETS or target in seen:
            raise MigrationError("inputs must uniquely name panel and server_final_response")
        seen.add(target)
        source = (manifest_path.parent / item.get("source", "")).resolve()
        output = staging / _plain_name(item.get("output", ""))
        if not source.is_file() or source.is_symlink() or staging == source.parent or staging in source.parents:
            raise MigrationError("source must be a regular file outside staging")
        original = source.read_bytes()
        if digest(original) != item.get("sha256"):
            raise MigrationError("source hash mismatch for %s" % target)
        if remove:
            changed = remove_migration(original)
        else:
            if BEGIN in original or END in original or PY_BEGIN in original or PY_END in original:
                raise MigrationError("existing or malformed migration marker in %s" % target)
            changed = _apply(original, operations, fragments, target)
        prepared.append((target, output, changed))
    if seen != TARGETS:
        raise MigrationError("both reviewed inputs are required")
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
    except (OSError, ValueError, MigrationError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
