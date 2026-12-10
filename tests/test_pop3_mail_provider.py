from __future__ import annotations

import pytest

from adapters.pop3_mail_provider import Pop3MailProvider
from core.mail_operations import MailOperationError
from core.mail_provider import MailProviderAccount, MailProviderCursor
from core.mail_runtime import MailRuntime, build_mail_poll_payload
from core.mail_state import MailStateStore


KEY = b"synthetic-private-namespace-key-only-for-tests!"
HEADERS = [
    b"From: Sender <sender@example.test>",
    b"Subject: Synthetic report",
    b"Date: Sat, 29 Nov 2025 12:00:00 +0000",
]


class FakePop:
    def __init__(self, uidls=None, *, status=b"+OK", top_status=b"+OK", bad_header=False):
        self.uidls = uidls if uidls is not None else [b"1 A", b"2 B", b"3 C"]
        self.status, self.top_status = status, top_status
        self.bad_header = bad_header
        self.calls = []

    def uidl(self):
        self.calls.append(("uidl",))
        return self.status, self.uidls, 20

    def top(self, number, lines):
        self.calls.append(("top", number, lines))
        headers = [b"X-Long: " + b"a"*70000] if self.bad_header else HEADERS
        return self.top_status, headers, 30

    def retr(self, *_):
        raise AssertionError("MUST NOT RETRIEVE BODY")

    def dele(self, *_):
        raise AssertionError("MUST NOT DELETE")


def account(ref="acct:pop3-1", query="all", max_poll=2):
    return MailProviderAccount.from_mapping({
        "schema": "skeleton.mail_provider_account.v1", "account_ref": ref,
        "provider": "pop3", "poll_interval_seconds": 300,
        "max_messages_per_poll": max_poll, "query": query,
    })


def provider(session=None, refs=frozenset({"acct:pop3-1"}), key=KEY):
    session = session or FakePop()
    return Pop3MailProvider(session_factory=lambda ref: session,
                            allowed_account_refs=refs, namespace_key=key), session


def test_normalized_existing_mail_provider_contract():
    p, s = provider()
    b = p.poll(account(), MailProviderCursor("acct:pop3-1"), max_messages=2)
    assert b.provider == "pop3"
    assert b.account_ref == "acct:pop3-1"
    assert len(b.messages) == 2
    assert b.messages[0].subject_hint == "Synthetic report"
    assert b.messages[0].body_preview == "Synthetic report"
    assert b.messages[0].sender_ref.startswith("sender:")
    assert b.next_cursor_ref == b.messages[1].provider_message_ref
    assert s.calls == [("uidl",), ("top", 1, 0), ("top", 2, 0)]


def test_round_robin_cursor_not_monotonic():
    p, s = provider()
    first = p.poll(account(), MailProviderCursor("acct:pop3-1"), max_messages=2)
    second = p.poll(account(), MailProviderCursor("acct:pop3-1", first.next_cursor_ref), max_messages=2)
    assert second.messages[0].provider_message_ref != first.messages[0].provider_message_ref
    assert second.messages[1].provider_message_ref == first.messages[0].provider_message_ref


def test_account_specific_hashes():
    pop = FakePop()
    p = Pop3MailProvider(session_factory=lambda ref: pop,
                         allowed_account_refs=frozenset({"acct:pop3-1", "acct:pop3-2"}),
                         namespace_key=KEY)
    a = p.poll(account(), MailProviderCursor("acct:pop3-1"), max_messages=1)
    b = p.poll(account("acct:pop3-2"), MailProviderCursor("acct:pop3-2"), max_messages=1)
    assert a.messages[0].provider_message_ref != b.messages[0].provider_message_ref


def test_unknown_account_rejected_without_transport():
    calls=[]
    p = Pop3MailProvider(session_factory=lambda ref: calls.append(ref),
                         allowed_account_refs=frozenset({"acct:pop3-1"}), namespace_key=KEY)
    with pytest.raises(MailOperationError, match="unregistered"):
        p.poll(account("acct:unregistered"), MailProviderCursor("acct:unregistered"), max_messages=1)
    assert calls == []


def test_cursor_cross_account_rejected():
    p, _ = provider()
    with pytest.raises(MailOperationError, match="unregistered"):
        p.poll(account(), MailProviderCursor("acct:pop3-2"), max_messages=2)


def test_reject_server_side_query_without_auth():
    calls=[]
    p=Pop3MailProvider(session_factory=lambda ref: calls.append(ref),
                       allowed_account_refs=frozenset({"acct:pop3-1"}), namespace_key=KEY)
    with pytest.raises(MailOperationError, match="POP3 server query"):
        p.poll(account(query="newer_than:7d"), MailProviderCursor("acct:pop3-1"), max_messages=1)
    assert not calls


def test_bad_limit():
    p, _ = provider()
    with pytest.raises(MailOperationError):
        p.poll(account(), MailProviderCursor("acct:pop3-1"), max_messages=0)


def test_invalid_uidl_status():
    p, _ = provider(FakePop(status=b"-ERR"))
    with pytest.raises(MailOperationError, match="invalid UIDL"):
        p.poll(account(), MailProviderCursor("acct:pop3-1"), max_messages=2)


def test_duplicate_uidl():
    p, _ = provider(FakePop([b"1 A", b"2 A"]))
    with pytest.raises(MailOperationError, match="duplicate"):
        p.poll(account(), MailProviderCursor("acct:pop3-1"), max_messages=2)


def test_bad_top_status():
    p, _ = provider(FakePop(top_status=b"-ERR"))
    with pytest.raises(MailOperationError, match="invalid header"):
        p.poll(account(), MailProviderCursor("acct:pop3-1"), max_messages=2)


def test_large_headers_rejected():
    p, _ = provider(FakePop(bad_header=True))
    with pytest.raises(MailOperationError, match="too large"):
        p.poll(account(), MailProviderCursor("acct:pop3-1"), max_messages=2)


def test_bad_session_always_closed():
    class BadSession:
        def __init__(self): self.closed = False
        def close(self): self.closed = True
    session=BadSession()
    p=Pop3MailProvider(session_factory=lambda _ref: session,
                       allowed_account_refs=frozenset({"acct:pop3-1"}), namespace_key=KEY)
    with pytest.raises(MailOperationError,match="registered TOP/UIDL"):
        p.poll(account(),MailProviderCursor("acct:pop3-1"),max_messages=1)
    assert session.closed is True


def test_missing_session():
    p=Pop3MailProvider(session_factory=lambda ref: None,
                       allowed_account_refs=frozenset({"acct:pop3-1"}), namespace_key=KEY)
    with pytest.raises(MailOperationError, match="registered TOP/UIDL"):
        p.poll(account(), MailProviderCursor("acct:pop3-1"), max_messages=2)


def test_empty_inventory():
    p, _ = provider(FakePop([]))
    b=p.poll(account(), MailProviderCursor("acct:pop3-1"), max_messages=2)
    assert b.messages == ()


def test_invalid_key():
    with pytest.raises(ValueError):
        Pop3MailProvider(session_factory=lambda x: FakePop(),
                         allowed_account_refs=frozenset({"acct:pop3-1"}), namespace_key=b"short")


def test_existing_mail_runtime_accepts_adapter(tmp_path):
    p, session = provider(FakePop([b"1 A"]))
    runtime=MailRuntime(
        state_store=MailStateStore(tmp_path / "existing_mail_state.sqlite3"),
        providers={"pop3": p}, clock=lambda: 1764417600,
    )
    packet=build_mail_poll_payload(account(max_poll=1))["task_packet"]
    first=runtime.process_poll_packet(packet)
    second=runtime.process_poll_packet(packet)
    assert first["processed"] == 1
    assert first["provider"] == "pop3"
    assert second["replayed"] == 1
    assert first["external_side_effects_executed"] is False
    assert set(name for name,*_ in session.calls) == {"uidl", "top"}
