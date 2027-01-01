#!/usr/bin/env python3
"""Stage the narrowly-scoped Exo panel footer v1.5 source change offline."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import tempfile
from pathlib import Path


FOOTER_ID = "exo-footer-signature"
OLD_LABEL = "Metro"
NEW_LABEL = "Metro v1.5"


class TransformError(ValueError):
    """The input does not satisfy the guarded transform contract."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _replace_once(value: str, old: str, new: str, context: str) -> str:
    count = value.count(old)
    if count != 1:
        raise TransformError("%s: expected one %r anchor, found %d" % (context, old, count))
    return value.replace(old, new, 1)


def transform(source: bytes, expected_sha256: str) -> bytes:
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise TransformError("expected SHA-256 must be 64 lowercase hexadecimal characters")
    actual = sha256(source)
    if actual != expected_sha256:
        raise TransformError("input SHA-256 mismatch: expected %s, got %s" % (expected_sha256, actual))

    try:
        text = source.decode("utf-8")
    except UnicodeDecodeError as error:
        raise TransformError("input must be UTF-8 HTML") from error

    footer_pattern = re.compile(
        r"<(?P<tag>[A-Za-z][A-Za-z0-9:-]*)\b"
        r"(?=[^>]*\bid=[\"']" + re.escape(FOOTER_ID) + r"[\"'])[^>]*>"
        r"(?P<body>.*?)</(?P=tag)\s*>",
        re.DOTALL,
    )
    footers = list(footer_pattern.finditer(text))
    if len(footers) != 1:
        raise TransformError("expected one footer element with id %r, found %d" % (FOOTER_ID, len(footers)))

    script_pattern = re.compile(r"<script\b[^>]*>(?P<body>.*?)</script\s*>", re.DOTALL | re.IGNORECASE)
    timer_scripts = [
        match
        for match in script_pattern.finditer(text)
        if FOOTER_ID in match.group("body") and OLD_LABEL in match.group("body")
    ]
    if len(timer_scripts) != 1:
        raise TransformError("expected one timer script containing the footer id and Metro, found %d" % len(timer_scripts))

    footer = footers[0]
    timer = timer_scripts[0]
    if not (footer.end() <= timer.start() or timer.end() <= footer.start()):
        raise TransformError("footer and timer anchors unexpectedly overlap")

    replacements = []
    for match, context in ((footer, "footer"), (timer, "timer updater")):
        replacements.append(
            (match.start(), match.end(), _replace_once(match.group(0), OLD_LABEL, NEW_LABEL, context))
        )
    for start, end, replacement in sorted(replacements, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text.encode("utf-8")


def stage(source_path: Path, output_path: Path, expected_sha256: str) -> str:
    if source_path.resolve() == output_path.resolve():
        raise TransformError("output must be separate from the source")
    result = transform(source_path.read_bytes(), expected_sha256)
    if output_path.is_symlink():
        raise TransformError("refusing to use a staged output symlink")
    if output_path.exists():
        if output_path.read_bytes() == result:
            return "unchanged"
        raise TransformError("staged output already exists with different content")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=".%s." % output_path.name, dir=str(output_path.parent))
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(result)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, output_path)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
    return "staged"


def rollback(output_path: Path, expected_sha256: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise TransformError("expected SHA-256 must be 64 lowercase hexadecimal characters")
    if not output_path.exists():
        return "absent"
    if not output_path.is_file() or output_path.is_symlink():
        raise TransformError("refusing to remove a non-regular staged output")
    actual = sha256(output_path.read_bytes())
    if actual != expected_sha256:
        raise TransformError("staged output SHA-256 mismatch: expected %s, got %s" % (expected_sha256, actual))
    output_path.unlink()
    return "removed"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-sha256")
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.rollback:
            if args.source is not None or args.expected_sha256 is None:
                parser.error("--rollback requires --output and --expected-sha256 only")
            print("rollback=%s output=%s" % (rollback(args.output, args.expected_sha256), args.output))
            return 0
        if args.source is None or args.expected_sha256 is None:
            parser.error("--source and --expected-sha256 are required unless --rollback is used")
        status = stage(args.source, args.output, args.expected_sha256)
        print("status=%s output=%s sha256=%s" % (status, args.output, sha256(args.output.read_bytes())))
        return 0
    except (OSError, TransformError) as error:
        print("error: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
