"""Hermetic end-to-end worker acceptance, no network/real account material."""
from __future__ import annotations

import json
import sys
import sqlite3

from scripts import mail_operations_worker as worker


def test_universal_worker_two_accounts_and_one_scheduler(tmp_path, monkeypatch, capsys):
    accounts = {
        "accounts": [
            {
                "schema": "skeleton.mail_provider_account.v1",
                "account_ref": "acct:gmail-primary",
                "provider": "gmail",
                "poll_interval_seconds": 60,
                "max_messages_per_poll": 1,
                "query": "synthetic",
            },
            {
                "schema": "skeleton.mail_provider_account.v1",
                "account_ref": "acct:pop3-iua-primary",
                "provider": "pop3",
                "poll_interval_seconds": 60,
                "max_messages_per_poll": 1,
                "query": "all",
            },
        ]
    }
    config = tmp_path / "synthetic-accounts.json"
    config.write_text(json.dumps(accounts), encoding="utf-8")
    fixture = tmp_path / "synthetic-messages.json"
    fixture.write_text(json.dumps({"messages": [{
        "provider": "static",
        "provider_message_ref": "same-provider-id",
        "received_at": 1764417600,
        "subject_hint": "Synthetic technical incident",
        "body_preview": "Synthetic deadline",
    }]}), encoding="utf-8")
    scheduler_db = tmp_path / "scheduler.sqlite"
    state_db = tmp_path / "state.sqlite"
    prefix = [
        "worker", "--account", str(config),
        "--scheduler-db", str(scheduler_db),
        "--mail-state-db", str(state_db),
        "--now", "1764417601",
    ]
    monkeypatch.setattr(sys, "argv", [*prefix, "register"])
    assert worker.main() == 0
    registration = json.loads(capsys.readouterr().out)
    assert registration["accounts_registered"] == 2

    monkeypatch.setattr(sys, "argv", [
        *prefix, "--provider-fixture", str(fixture), "tick",
    ])
    assert worker.main() == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["dispatch"]["done"] == 2, receipt
    with sqlite3.connect(state_db) as conn:
        recorded = conn.execute(
            "SELECT account_ref, status FROM message_states ORDER BY account_ref"
        ).fetchall()
    assert [row[0] for row in recorded] == [
        "acct:gmail-primary", "acct:pop3-iua-primary",
    ]

    # Repeat same clock tick: should not re-dispatch two finished tasks.
    assert worker.main() == 0
    again = json.loads(capsys.readouterr().out)
    assert again["dispatch"]["done"] == 0


def test_reject_duplicate_account_registration(tmp_path):
    account = {
        "schema": "skeleton.mail_provider_account.v1",
        "account_ref": "acct:gmail-primary", "provider": "gmail",
        "poll_interval_seconds": 60, "max_messages_per_poll": 1,
        "query": "synthetic",
    }
    cfg = tmp_path / "accounts.json"
    cfg.write_text(json.dumps({"accounts": [account, account]}), encoding="utf-8")
    import pytest
    with pytest.raises(ValueError, match="MAIL_DUPLICATE_ACCOUNT"):
        worker._load_accounts(cfg)


def test_unknown_account_cannot_use_registered_gmail_provider():
    from core.mail_provider import MailProviderAccount, MailProviderCursor
    from core.mail_operations import MailOperationError
    import pytest

    good = MailProviderAccount(
        "acct:gmail-primary", "gmail", 60, 1, "synthetic",
    )
    unknown = MailProviderAccount(
        "acct:gmail-other", "gmail", 60, 1, "synthetic",
    )
    router = worker._AccountProviderRouter(
        "gmail", {good.account_ref: good}, None,
    )
    with pytest.raises(MailOperationError, match="unregistered"):
        router.poll(
            unknown, MailProviderCursor(unknown.account_ref),
            max_messages=1,
        )
