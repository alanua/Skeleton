"""Shared SQLite claim concurrency: synthetic state only, no mailbox."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from core.mail_state import MailStateStore


def test_parallel_claim_gets_exactly_one_owner(tmp_path):
    path = tmp_path / "mail.sqlite"
    MailStateStore(path).initialize()
    gate = Barrier(8)

    def claim(_):
        gate.wait()
        return MailStateStore(path).claim_message(
            message_hash="d" * 64, account_ref="acct:test",
            now=1000, max_attempts=3,
        )[1]

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(claim, range(8)))
    assert results.count(True) == 1
    assert results.count(False) == 7
    state = MailStateStore(path).get_message("d" * 64)
    assert state.attempts == 1 and state.status == "processing"


def test_reclaim_only_after_expired_lease(tmp_path):
    store = MailStateStore(tmp_path / "state.sqlite")
    store.initialize()
    def claim(t):
        return store.claim_message(
            message_hash="d" * 64, account_ref="acct:test",
            now=t, max_attempts=3,
        )
    assert claim(1000)[1] is True
    assert claim(1001)[1] is False
    assert claim(1899)[1] is False
    assert claim(1900)[1] is True
    assert store.get_message("d" * 64).attempts == 2


def test_failed_message_retries_without_waiting_for_lease(tmp_path):
    store = MailStateStore(tmp_path / "state.sqlite")
    store.initialize()
    store.claim_message(
        message_hash="d" * 64, account_ref="acct:test",
        now=1000, max_attempts=3,
    )
    store.mark_message(
        message_hash="d" * 64, status="failed",
        reason="SYNTHETIC_FAILED", now=1001,
    )
    state, ok = store.claim_message(
        message_hash="d" * 64, account_ref="acct:test",
        now=1002, max_attempts=3,
    )
    assert ok and state.attempts == 2


def test_retry_limit_returns_blocked_lifecycle(tmp_path):
    store = MailStateStore(tmp_path / "state.sqlite")
    store.initialize()
    store.claim_message(
        message_hash="d" * 64, account_ref="acct:test",
        now=1000, max_attempts=1,
    )
    state, ok = store.claim_message(
        message_hash="d" * 64, account_ref="acct:test",
        now=1900, max_attempts=1,
    )
    assert ok is False
    assert state.status == "needs_operator"
    assert state.attempts == 1
    assert state.last_reason == "MAIL_RETRY_LIMIT_EXHAUSTED"


def test_legacy_hash_owned_by_other_account_is_not_claimed(tmp_path):
    store = MailStateStore(tmp_path / "state.sqlite")
    store.initialize()
    store.claim_message(
        message_hash="legacy-hash", account_ref="acct:first",
        now=1000, max_attempts=3,
    )
    state, ok = store.claim_message(
        message_hash="legacy-hash", account_ref="acct:second",
        now=1901, max_attempts=3,
    )
    assert ok is False
    assert state.account_ref == "acct:first"
    assert store.get_message("legacy-hash").attempts == 1
