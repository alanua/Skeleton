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
    state, ok = claim(1900)
    assert ok is False
    assert state.status == "needs_operator"
    assert state.attempts == 1
    assert state.last_reason == "MAIL_PROCESSING_LEASE_EXPIRED"
    assert claim(1901)[1] is False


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


def test_expired_processing_is_blocked_for_operator_not_reclaimed(tmp_path):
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
    assert state.last_reason == "MAIL_PROCESSING_LEASE_EXPIRED"
    # Never create a second owner, even well past the original lease.
    later, claimed = store.claim_message(
        message_hash="d" * 64, account_ref="acct:test",
        now=100000, max_attempts=3,
    )
    assert claimed is False and later.status == "needs_operator"
    assert later.attempts == 1
    assert any(
        item.get("state") == "BLOCKED"
        for item in store.pending_lifecycle_work()
    )


def test_failed_retry_limit_requires_operator(tmp_path):
    store = MailStateStore(tmp_path / "state.sqlite")
    store.initialize()
    store.claim_message(
        message_hash="d" * 64, account_ref="acct:test",
        now=1000, max_attempts=1,
    )
    store.mark_message(
        message_hash="d" * 64, status="failed",
        reason="SYNTHETIC_FAILED", now=1001,
    )
    state, ok = store.claim_message(
        message_hash="d" * 64, account_ref="acct:test",
        now=1002, max_attempts=1,
    )
    assert not ok and state.status == "needs_operator"
    assert state.last_reason == "MAIL_RETRY_LIMIT_EXHAUSTED"
    assert state.attempts == 1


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
