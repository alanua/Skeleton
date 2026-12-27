"""Operator-only bootstrap tests; all UUIDs and encryption are synthetic."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace
import pytest

from scripts import mail_reference_index_bootstrap as bootstrap


LOGIN = "11111111-2222-3333-4444-555555555555"
PASSWORD = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


def _input(value):
    return io.TextIOWrapper(io.BytesIO(json.dumps(value).encode("utf-8")))


def test_two_refs_registered_only_to_fixed_mail_service():
    x = bootstrap._read_private_input(_input({
        "login_ref": "bitwarden-sm:" + LOGIN,
        "password_ref": PASSWORD,
    }))
    assert x["schema"] == "skeleton.secret_reference_index.v1"
    assert x["registrations"] == [
        {"service_id": "mail-pop3-iua", "alias": "login",
         "provider": "bitwarden", "reference_id": LOGIN},
        {"service_id": "mail-pop3-iua", "alias": "password",
         "provider": "bitwarden", "reference_id": PASSWORD},
    ]


@pytest.mark.parametrize("value", [
    {"login_ref": LOGIN, "password_ref": LOGIN},
    {"login_ref": "invalid", "password_ref": PASSWORD},
    {"login_ref": "bitwarden-sm:not-a-uuid", "password_ref": PASSWORD},
    {"login_ref": LOGIN, "password_ref": PASSWORD, "extra": "other"},
    {"login_ref": LOGIN},
    [LOGIN, PASSWORD],
    {"login_ref": "", "password_ref": PASSWORD},
])
def test_invalid_or_unregistered_fields_fail_closed(value):
    with pytest.raises(ValueError):
        bootstrap._read_private_input(_input(value))


def test_input_size_fails_closed():
    stream = io.TextIOWrapper(io.BytesIO(b"x" * 600))
    with pytest.raises(ValueError, match="input_bounds"):
        bootstrap._read_private_input(stream)


@pytest.mark.skipif(sys.platform == "win32", reason="requires POSIX directory sync")
def test_encrypt_atomic_private_index_without_runner_touch(tmp_path, monkeypatch):
    parent = tmp_path / "encrypted"
    parent.mkdir(mode=0o700)
    target = parent / "mail-secret-reference-index.cred"
    monkeypatch.setattr(bootstrap, "ENCRYPTED_INDEX_PATH", target)
    calls = []
    cleartext = {}
    def fake_run(argv, **kwargs):
        calls.append(tuple(argv))
        if argv[1] == "encrypt":
            cleartext["bytes"] = kwargs["input"]
            Path(argv[-1]).write_bytes(b"synthetic-encrypted-only")
            return SimpleNamespace(returncode=0)
        if argv[1] == "decrypt":
            return SimpleNamespace(returncode=0, stdout=cleartext["bytes"])
        raise AssertionError("Unexpected action")
    monkeypatch.setattr(bootstrap.subprocess, "run", fake_run)
    x = bootstrap._read_private_input(_input({
        "login_ref": LOGIN, "password_ref": PASSWORD,
    }))
    bootstrap._write_encrypted_index(x)
    assert target.read_bytes() == b"synthetic-encrypted-only"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert len(calls) == 2
    assert all("runner" not in str(a) for a in calls)
    with pytest.raises(ValueError, match="existing_index"):
        bootstrap._write_encrypted_index(x)


@pytest.mark.skipif(sys.platform == "win32", reason="requires POSIX directory sync")
def test_tampered_encryption_cannot_activate_index(tmp_path, monkeypatch):
    parent = tmp_path / "encrypted"
    parent.mkdir(mode=0o700)
    target = parent / "mail-secret-reference-index.cred"
    monkeypatch.setattr(bootstrap, "ENCRYPTED_INDEX_PATH", target)
    def fake_run(argv, **kwargs):
        if argv[1] == "encrypt":
            Path(argv[-1]).write_bytes(b"synthetic-ciphertext")
            return SimpleNamespace(returncode=0)
        return SimpleNamespace(returncode=0, stdout=b"wrong")
    monkeypatch.setattr(bootstrap.subprocess, "run", fake_run)
    x = bootstrap._read_private_input(_input({
        "login_ref": LOGIN, "password_ref": PASSWORD,
    }))
    with pytest.raises(ValueError, match="round_trip_failed"):
        bootstrap._write_encrypted_index(x)
    assert not target.exists()
    assert not list(parent.glob(".mail-index.*"))


def test_main_no_secret_or_reference_echo(monkeypatch, capsys):
    monkeypatch.setattr(bootstrap.os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(bootstrap.sys, "stdin", _input({
        "login_ref": LOGIN, "password_ref": PASSWORD,
    }))
    def unavailable(payload):
        raise ValueError("private path absent")
    monkeypatch.setattr(bootstrap, "_write_encrypted_index", unavailable)
    assert bootstrap.main() == 2
    output = capsys.readouterr().out
    assert output == "MAIL_REFERENCE_INDEX=BLOCKED\n"
    assert LOGIN not in output and PASSWORD not in output


def test_main_rejects_argument_or_non_root(monkeypatch):
    monkeypatch.setattr(bootstrap.sys, "argv", ["bootstrap", "--unsafe"])
    monkeypatch.setattr(bootstrap.os, "geteuid", lambda: 0, raising=False)
    assert bootstrap.main() == 2
