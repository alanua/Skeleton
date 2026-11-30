"""Account-scoped mail identity, preserving pre-v2 persisted state."""
from __future__ import annotations

from core.mail_operations import MailEnvelope
from core.mail_provider import MailProviderAccount, StaticMailProvider
from core.mail_runtime import MailRuntime, build_mail_poll_payload
from core.mail_state import MailStateStore


MESSAGE = {
    "provider": "static",
    "provider_message_ref": "same-provider-id",
    "received_at": 1764417600,
    "subject_hint": "Synthetic urgent report",
    "body_preview": "Synthetic important deadline",
}
NOW = 1764417601


def account(alias):
    return MailProviderAccount(
        account_ref=alias, provider="static",
        poll_interval_seconds=300, max_messages_per_poll=1, query="synthetic",
    )


def setup(tmp_path):
    store = MailStateStore(tmp_path / "shared-mail.sqlite3")
    runtime = MailRuntime(
        state_store=store,
        providers={"static": StaticMailProvider([MESSAGE])},
        clock=lambda: NOW,
    )
    return store, runtime


def poll(runtime, alias):
    return runtime.process_poll_packet(build_mail_poll_payload(account(alias))["task_packet"])


def old_hash():
    return MailEnvelope.from_mapping(MESSAGE).stable_message_hash()


def test_same_message_id_in_two_accounts_is_not_suppressed(tmp_path):
    store, runtime = setup(tmp_path)
    a = poll(runtime, "acct:mailbox-alpha")
    b = poll(runtime, "acct:mailbox-beta")
    assert a["processed"] == b["processed"] == 1
    assert a["replayed"] == b["replayed"] == 0
    assert store.get_message(store.resolve_message_hash(
        account_ref="acct:mailbox-alpha", legacy_message_hash=old_hash()
    )).account_ref == "acct:mailbox-alpha"
    assert store.get_message(store.resolve_message_hash(
        account_ref="acct:mailbox-beta", legacy_message_hash=old_hash()
    )).account_ref == "acct:mailbox-beta"


def test_repeated_poll_within_each_account_is_idempotent(tmp_path):
    store, runtime = setup(tmp_path)
    poll(runtime, "acct:mailbox-alpha")
    poll(runtime, "acct:mailbox-beta")
    a = poll(runtime, "acct:mailbox-alpha")
    b = poll(runtime, "acct:mailbox-beta")
    assert a["processed"] == b["processed"] == 0
    assert a["replayed"] == b["replayed"] == 1


def test_new_account_hash_is_deterministic_between_instances(tmp_path):
    store, runtime = setup(tmp_path)
    store.initialize()
    a = store.resolve_message_hash(
        account_ref="acct:mailbox-alpha", legacy_message_hash=old_hash()
    )
    assert a != old_hash()
    reopened = MailStateStore(store.db_path)
    b = reopened.resolve_message_hash(
        account_ref="acct:mailbox-alpha", legacy_message_hash=old_hash()
    )
    assert a == b


def test_existing_legacy_ignored_mail_stays_ignored_after_upgrade(tmp_path):
    store, runtime = setup(tmp_path)
    store.initialize()
    legacy = old_hash()
    _, new = store.claim_message(
        message_hash=legacy, account_ref="acct:mailbox-alpha",
        now=NOW-1, max_attempts=3
    )
    assert new
    store.mark_message(
        message_hash=legacy, status="ignored", reason="MAIL_IGNORED", now=NOW
    )
    response = poll(runtime, "acct:mailbox-alpha")
    assert response["processed"] == 0
    assert response["replayed"] == 1
    assert store.get_message(legacy).status == "ignored"
    # No parallel v2 entry for same-account legacy mail.
    with store._connect() as con:
        rows = con.execute(
            "SELECT message_hash FROM message_states WHERE account_ref=?",
            ("acct:mailbox-alpha",),
        ).fetchall()
    assert [row[0] for row in rows] == [legacy]


def test_legacy_record_does_not_block_second_account(tmp_path):
    store, runtime = setup(tmp_path)
    store.initialize()
    legacy = old_hash()
    store.claim_message(
        message_hash=legacy, account_ref="acct:mailbox-alpha",
        now=NOW-1, max_attempts=3
    )
    store.mark_message(
        message_hash=legacy, status="ignored", reason="MAIL_IGNORED", now=NOW
    )
    b = poll(runtime, "acct:mailbox-beta")
    assert b["processed"] == 1
    assert b["replayed"] == 0
    assert store.get_message(legacy).account_ref == "acct:mailbox-alpha"
    assert store.get_message(legacy).status == "ignored"
    account_b_hash = store.resolve_message_hash(
        account_ref="acct:mailbox-beta", legacy_message_hash=legacy
    )
    assert account_b_hash != legacy
    assert store.get_message(account_b_hash).account_ref == "acct:mailbox-beta"


def test_legacy_retry_state_and_lifecycle_continue_without_rekey(tmp_path):
    store, runtime = setup(tmp_path)
    store.initialize()
    legacy = old_hash()
    store.claim_message(
        message_hash=legacy, account_ref="acct:mailbox-alpha",
        now=NOW-5, max_attempts=3
    )
    assert store.resolve_message_hash(
        account_ref="acct:mailbox-alpha", legacy_message_hash=legacy
    ) == legacy
    # The existing in-flight claim is not stolen. An explicit failed state
    # is the only safe retry path under the atomic claim gate.
    store.mark_message(
        message_hash=legacy, status="failed", reason="SYNTHETIC_FAILED",
        now=NOW - 3,
    )
    response = poll(runtime, "acct:mailbox-alpha")
    assert response["processed"] == 1
    assert store.get_message(legacy).attempts == 2


def test_persisted_identities_survive_reopening_database(tmp_path):
    store, runtime = setup(tmp_path)
    assert poll(runtime, "acct:mailbox-alpha")["processed"] == 1
    assert poll(runtime, "acct:mailbox-beta")["processed"] == 1
    reopened = MailRuntime(
        state_store=MailStateStore(store.db_path),
        providers={"static": StaticMailProvider([MESSAGE])},
        clock=lambda: NOW+1,
    )
    assert poll(reopened, "acct:mailbox-alpha")["replayed"] == 1
    assert poll(reopened, "acct:mailbox-beta")["replayed"] == 1
