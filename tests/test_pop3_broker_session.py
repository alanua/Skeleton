from __future__ import annotations

import ssl
import pytest

from adapters.pop3_broker_session import (
    TrustedPop3Endpoint, RegisteredPop3SessionFactory,
    RegisteredPop3SessionError,
)
from adapters.pop3_mail_provider import Pop3MailProvider
from core.credential_broker import CredentialBroker, InProcessCredentialAdapter
from core.secret_store import (
    ResolvedSecret, SecretMissing, SecretReference, SecretResolutionContext
)
from core.service_credentials import ServiceCredentialBinding, ServiceCredentialCatalog
from core.mail_provider import MailProviderAccount, MailProviderCursor


CTX = SecretResolutionContext("test-device", "mail-read", "mail_poll")
VALUES = {"login": "synthetic@example.test", "password": "synthetic-secret"}
ENDPOINT = TrustedPop3Endpoint("acct:pop3-iua-primary", "mail-pop3-iua", "pop.ua.fm")


class MockStore:
    provider = "bitwarden"

    def __init__(self, missing=None):
        self.missing = missing
        self.calls = []

    def resolve(self, reference, context):
        field = reference.reference_id.removeprefix("fake:")
        self.calls.append(field)
        if field == self.missing:
            raise SecretMissing("synthetic_missing")
        return ResolvedSecret(VALUES[field])


class MockTransport:
    def __init__(self, fail_auth=False):
        self.calls = []
        self.fail_auth = fail_auth

    def user(self, login):
        self.calls.append("USER")
        assert login == VALUES["login"]

    def pass_(self, password):
        self.calls.append("PASS")
        assert password == VALUES["password"]
        if self.fail_auth:
            raise ValueError("synthetic failed authentication")

    def uidl(self):
        self.calls.append("UIDL")
        return (b"+OK", [b"1 synthetic-msg"], 20)

    def top(self, number, lines):
        self.calls.append("TOP0")
        assert (number, lines) == (1, 0)
        return (b"+OK", [b"Subject: Test message", b"From: fake@example.test"], 40)

    def quit(self):
        self.calls.append("QUIT")

    def close(self):
        self.calls.append("CLOSE")

    def dele(self, *_):
        raise AssertionError("MUST NEVER DELETE")

    def retr(self, *_):
        raise AssertionError("MUST NEVER FETCH BODY")


def make_factory(*, missing=None, fail_auth=False, mismatch_target=False,
                 allow_read=True, read_verifier=None):
    transport = MockTransport(fail_auth=fail_auth)
    destinations = []

    def connect(host, port, *, timeout, context):
        destinations.append((host, port, timeout, context))
        return transport

    verifier = read_verifier if read_verifier is not None else (lambda account, action: allow_read)
    factory = RegisteredPop3SessionFactory(ENDPOINT, connector=connect,
                                          read_authorization=verifier)
    bindings = []
    for field in ("login", "password"):
        bindings.append(ServiceCredentialBinding(
            service_id="mail-pop3-iua",
            alias=field,
            reference=SecretReference("bitwarden", "fake:" + field),
            context=CTX,
            action_id="mail.pop3.readonly",
            adapter_id="in_process",
            target_id=("other.target" if mismatch_target and field == "login"
                       else "mail.pop3.iua.primary." + field),
        ))
    store = MockStore(missing=missing)
    broker = CredentialBroker(
        catalog=ServiceCredentialCatalog(bindings),
        stores={"bitwarden": store},
        adapters={"in_process": InProcessCredentialAdapter(factory.targets())},
        runtime_contexts={"mail-pop3-iua": CTX},
    )
    factory.bind_broker(broker)
    return factory, transport, store, destinations


def test_canonical_broker_creates_readonly_session():
    factory, transport, store, destinations = make_factory()
    session = factory("acct:pop3-iua-primary")
    assert transport.calls == ["USER", "PASS"]
    assert store.calls == ["login", "password"]
    host,port,timeout,tls = destinations[0]
    assert (host,port,timeout) == ("pop.ua.fm",995,12)
    assert isinstance(tls,ssl.SSLContext) and tls.check_hostname
    assert tls.verify_mode == ssl.CERT_REQUIRED
    assert session.uidl()[0] == b"+OK"
    session.close()
    assert transport.calls == ["USER", "PASS", "UIDL", "QUIT"]


def test_readonly_surface_has_no_delete_or_retr():
    factory,_,_,_ = make_factory()
    session = factory("acct:pop3-iua-primary")
    assert not hasattr(session,"dele")
    assert not hasattr(session,"retr")
    with pytest.raises(RegisteredPop3SessionError, match="HEADERS_ONLY"):
        session.top(1,1)
    session.close()


def test_missing_trusted_read_verifier_rejected_at_constructor():
    with pytest.raises(TypeError):
        RegisteredPop3SessionFactory(ENDPOINT, connector=lambda *_a, **_kw: None)
    with pytest.raises(RegisteredPop3SessionError, match="TRUSTED_AUTHORIZATION_MISSING"):
        RegisteredPop3SessionFactory(ENDPOINT, read_authorization=None)


def test_denied_read_permission_no_secret_resolution_or_network():
    factory, transport, store, destinations = make_factory(allow_read=False)
    with pytest.raises(RegisteredPop3SessionError, match="READ_AUTHORIZATION_REQUIRED"):
        factory("acct:pop3-iua-primary")
    assert store.calls == []
    assert destinations == []
    assert factory._login is None
    assert factory._password is None


def test_read_verifier_exception_fails_closed():
    def fail(_account, _action):
        raise RuntimeError("PRIVATE VERIFIER ERROR")
    factory, transport, store, destinations = make_factory(read_verifier=fail)
    with pytest.raises(RegisteredPop3SessionError, match="READ_AUTHORIZATION_REQUIRED") as error:
        factory("acct:pop3-iua-primary")
    assert "PRIVATE" not in str(error.value)
    assert store.calls == []
    assert destinations == []


def test_read_verifier_receives_exact_identity_and_action():
    seen = []
    def check(account, action):
        seen.append((account, action))
        return account == "acct:pop3-iua-primary" and action == "mail.pop3.readonly"
    factory, transport, store, destinations = make_factory(read_verifier=check)
    session = factory("acct:pop3-iua-primary")
    session.close()
    assert seen == [("acct:pop3-iua-primary", "mail.pop3.readonly")]


def test_wrong_account_rejected_before_broker_or_network():
    factory,transport,store,destinations=make_factory()
    with pytest.raises(RegisteredPop3SessionError,match="SCOPE_DENIED"):
        factory("acct:other")
    assert store.calls == []
    assert destinations == []


def test_missing_password_does_not_connect():
    factory,transport,store,destinations=make_factory(missing="password")
    with pytest.raises(RegisteredPop3SessionError,match="CREDENTIAL_NOT_AVAILABLE"):
        factory("acct:pop3-iua-primary")
    assert destinations == []


def test_target_mismatch_does_not_connect():
    factory,transport,store,destinations=make_factory(mismatch_target=True)
    with pytest.raises(RegisteredPop3SessionError,match="CREDENTIAL_NOT_AVAILABLE"):
        factory("acct:pop3-iua-primary")
    assert destinations == []


def test_failed_auth_closes_socket():
    factory,transport,store,destinations=make_factory(fail_auth=True)
    with pytest.raises(RegisteredPop3SessionError,match="AUTH_FAILED"):
        factory("acct:pop3-iua-primary")
    assert transport.calls == ["USER","PASS","CLOSE"]


def test_invalid_endpoint_host_denied():
    with pytest.raises(RegisteredPop3SessionError,match="ENDPOINT_NOT_REGISTERED"):
        TrustedPop3Endpoint("acct:pop3-iua-primary","mail-pop3-iua","evil.invalid")


def test_factory_requires_broker():
    f=RegisteredPop3SessionFactory(ENDPOINT,connector=lambda *_a,**_k:None,
                                   read_authorization=lambda account, action: True)
    with pytest.raises(RegisteredPop3SessionError,match="SCOPE_DENIED"):
        f("acct:pop3-iua-primary")


def test_failed_auth_does_not_leave_private_material():
    factory,transport,store,destinations=make_factory(fail_auth=True)
    with pytest.raises(RegisteredPop3SessionError,match="AUTH_FAILED"):
        factory("acct:pop3-iua-primary")
    assert factory._login is None
    assert factory._password is None
    assert factory._active is False


def test_broker_cannot_be_rebound():
    factory,transport,store,destinations=make_factory()
    with pytest.raises(RegisteredPop3SessionError,match="BROKER_BINDING_REJECTED"):
        factory.bind_broker(factory._broker)


def test_closed_connection_cannot_be_reused():
    factory,transport,store,destinations=make_factory()
    session=factory("acct:pop3-iua-primary")
    session.close()
    session.close()
    assert transport.calls.count("QUIT") == 1
    with pytest.raises(RegisteredPop3SessionError,match="SESSION_CLOSED"):
        session.uidl()


def test_pop3_provider_closes_transport_on_uidl_failure():
    factory,transport,store,destinations=make_factory()
    def failed_uidl():
        transport.calls.append("UIDL")
        raise OSError("synthetic disconnect")
    transport.uidl = failed_uidl
    provider=Pop3MailProvider(
        session_factory=factory,
        allowed_account_refs=frozenset({"acct:pop3-iua-primary"}),
        namespace_key=b"synthetic-dedicated-private-key-for-tests-12345",
    )
    account=MailProviderAccount("acct:pop3-iua-primary","pop3",300,1,"all")
    from core.mail_operations import MailOperationError
    with pytest.raises(MailOperationError,match="read-only UIDL"):
        provider.poll(account,MailProviderCursor(account.account_ref),max_messages=1)
    assert transport.calls == ["USER","PASS","UIDL","QUIT"]


def test_pop3_provider_closes_factory_owned_transport():
    factory,transport,store,destinations=make_factory()
    provider=Pop3MailProvider(
        session_factory=factory,
        allowed_account_refs=frozenset({"acct:pop3-iua-primary"}),
        namespace_key=b"synthetic-dedicated-private-key-for-tests-12345",
    )
    account=MailProviderAccount(
        "acct:pop3-iua-primary","pop3",300,1,"all"
    )
    batch=provider.poll(account,MailProviderCursor(account.account_ref),max_messages=1)
    assert len(batch.messages) == 1
    assert transport.calls == ["USER","PASS","UIDL","TOP0","QUIT"]
