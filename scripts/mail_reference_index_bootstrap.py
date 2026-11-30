#!/usr/bin/env python3
"""Operator-only, fail-closed registration of two opaque UA.FM references.

Consumes private JSON from stdin inside the trusted operator environment.
Does not read vault values, list secrets, touch Runner credentials or log refs.
Requires root on Hetzner; not called by the unattended mail worker.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import uuid


SERVICE_ID = "mail-pop3-iua"
SCHEMA = "skeleton.secret_reference_index.v1"
CREDENTIAL_NAME = "skeleton-secret-reference-index"
ENCRYPTED_INDEX_PATH = Path(
    "/etc/skeleton/credstore.encrypted/mail-secret-reference-index.cred"
)
SYSTEMD_CREDS = "/usr/bin/systemd-creds"
INPUT_LIMIT_BYTES = 512


def _canonical_uuid(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("invalid_reference")
    if value.startswith("bitwarden-sm:"):
        value = value.removeprefix("bitwarden-sm:")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        raise ValueError("invalid_reference") from None
    if str(parsed) != value:
        raise ValueError("invalid_reference")
    return value


def _read_private_input(stream) -> dict[str, object]:
    raw = stream.buffer.read(INPUT_LIMIT_BYTES + 1)
    if not raw or len(raw) > INPUT_LIMIT_BYTES:
        raise ValueError("input_bounds")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise ValueError("invalid_json") from None
    if not isinstance(payload, dict) or set(payload) != {"login_ref", "password_ref"}:
        raise ValueError("invalid_fields")
    login = _canonical_uuid(payload["login_ref"])
    password = _canonical_uuid(payload["password_ref"])
    if login == password:
        raise ValueError("duplicate_references")
    return {
        "schema": SCHEMA,
        "registrations": [
            {"service_id": SERVICE_ID, "alias": alias, "provider": "bitwarden",
             "reference_id": value}
            for alias, value in (("login", login), ("password", password))
        ],
    }


def _write_encrypted_index(payload: dict[str, object]) -> None:
    target = ENCRYPTED_INDEX_PATH
    parent = target.parent
    if not parent.is_dir() or parent.is_symlink():
        raise ValueError("trusted_directory_required")
    if parent.stat().st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ValueError("unsafe_directory_permissions")
    if target.exists() or target.is_symlink():
        raise ValueError("existing_index_not_overwritten")

    body = (json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n").encode()
    fd, path = tempfile.mkstemp(prefix=".mail-index.", suffix=".encrypted",
                                dir=parent)
    os.close(fd)
    temp = Path(path)
    temp.unlink()
    try:
        encrypted = subprocess.run(
            [SYSTEMD_CREDS, "encrypt", f"--name={CREDENTIAL_NAME}", "-", str(temp)],
            input=body, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=False, timeout=30,
        )
        if encrypted.returncode or not temp.is_file() or temp.is_symlink():
            raise ValueError("encryption_failed")
        decrypted = subprocess.run(
            [SYSTEMD_CREDS, "decrypt", f"--name={CREDENTIAL_NAME}", str(temp), "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            check=False, timeout=30,
        )
        if decrypted.returncode or decrypted.stdout != body:
            raise ValueError("round_trip_failed")
        os.chmod(temp, 0o600)
        # Recheck the target after potentially expensive encryption.
        if target.exists() or target.is_symlink():
            raise ValueError("concurrent_index_exists")
        os.replace(temp, target)
        dir_fd = os.open(parent, os.O_DIRECTORY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        if temp.exists():
            temp.unlink()


def main() -> int:
    try:
        if len(sys.argv) != 1 or os.geteuid() != 0:
            raise ValueError("operator_privilege_required")
        payload = _read_private_input(sys.stdin)
        _write_encrypted_index(payload)
    except (OSError, ValueError, subprocess.SubprocessError):
        print("MAIL_REFERENCE_INDEX=BLOCKED")
        return 2
    print("MAIL_REFERENCE_INDEX=REGISTERED; ACCOUNT_COUNT=1; REF_COUNT=2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
