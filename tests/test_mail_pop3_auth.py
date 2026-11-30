from __future__ import annotations

import poplib
import ssl
import unittest

from core.credential_broker import CredentialBroker, InProcessCredentialAdapter
from core.secret_store import (
    ResolvedSecret, SecretMissing, SecretReference, SecretResolutionContext
)
from core.service_credentials import ServiceCredentialBinding, ServiceCredentialCatalog
from integrations.mail_pop3_auth import Pop3AuthReceipt, Pop3AuthSession, Pop3TrustedConfig


CFG = Pop3TrustedConfig("acct-a", "mail-a", "pop.ua.fm", frozenset({"pop.ua.fm"}))
CTX = SecretResolutionContext("test-machine", "test-mail", "test-auth")
VALUES = {"ref-login": "synthetic@example.test", "ref-password": "synthetic-passphrase"}


class FakeStore:
    provider = "bitwarden"

    def __init__(self, values=None):
        self.values = VALUES if values is None else values
        self.calls = []

    def resolve(self, reference, context):
        self.calls.append(reference.reference_id)
        if reference.reference_id not in self.values:
            raise SecretMissing("synthetic_missing")
        return ResolvedSecret(self.values[reference.reference_id])


class FakePop:
    def __init__(self, reject=False):
        self.calls = []
        self.reject = reject

    def user(self, username):
        self.calls.append("USER")
        assert username == VALUES["ref-login"]

    def pass_(self, value):
        self.calls.append("PASS")
        assert value == VALUES["ref-password"]
        if self.reject:
            raise poplib.error_proto("-ERR synthetic auth")

    def quit(self):
        self.calls.append("QUIT")


def make_session(*, allow=True, store=None, reject=False, connect_error=None,
                 password_alias="password", service="mail-a", login_target=None):
    observed = {"connections": [], "verifier": []}
    fakepop = FakePop(reject=reject)

    def verify(grant, account_id, action_id):
        observed["verifier"].append((grant, account_id, action_id))
        return allow and grant == "synthetic-operator-grant"

    def connect(host, port, *, timeout, context):
        observed["connections"].append((host, port, timeout, context))
        if connect_error:
            raise connect_error
        return fakepop

    session = Pop3AuthSession(CFG, verifier=verify, connect=connect)
    targets = session.targets()
    bindings = []
    for alias, ref, field in (
        ("login", "ref-login", "login"), (password_alias, "ref-password", "password")
    ):
        target = login_target if field == "login" and login_target else f"mail.acct-a.auth.{field}"
        bindings.append(ServiceCredentialBinding(
            service_id=service,
            alias=alias,
            reference=SecretReference("bitwarden", ref),
            context=CTX,
            action_id="mail.auth",
            adapter_id="in_process",
            target_id=target,
        ))
    memory_store = FakeStore() if store is None else store
    broker = CredentialBroker(
        catalog=ServiceCredentialCatalog(bindings),
        stores={"bitwarden": memory_store},
        adapters={"in_process": InProcessCredentialAdapter(targets)},
        runtime_contexts={service: CTX},
    )
    return session, broker, memory_store, observed, fakepop


class Pop3BrokerContractTests(unittest.TestCase):
    def test_allowed_one_shot(self):
        s,b,store,obs,pop = make_session()
        result = s.run(broker=b, grant="synthetic-operator-grant")
        self.assertEqual(result, Pop3AuthReceipt("AUTHORIZED", "NONE"))
        self.assertEqual(pop.calls, ["USER", "PASS", "QUIT"])
        self.assertEqual(store.calls, ["ref-login", "ref-password"])
        self.assertEqual(len(obs["connections"]), 1)

    def test_tls_config(self):
        s,b,_,obs,_ = make_session()
        s.run(broker=b, grant="synthetic-operator-grant")
        host,port,timeout,context = obs["connections"][0]
        self.assertEqual((host,port,timeout), ("pop.ua.fm",995,12))
        self.assertIsInstance(context, ssl.SSLContext)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_denied_grant_no_broker_calls(self):
        s,b,store,obs,pop = make_session()
        self.assertEqual(s.run(broker=b, grant="wrong").reason, "AUTHORIZATION_REQUIRED")
        self.assertEqual(store.calls, [])
        self.assertEqual(obs["connections"], [])

    def test_false_verifier_no_use(self):
        s,b,store,obs,_ = make_session(allow=False)
        self.assertEqual(s.run(broker=b, grant="synthetic-operator-grant").status, "BLOCKED")
        self.assertEqual(store.calls, [])

    def test_missing_password(self):
        store = FakeStore({"ref-login": VALUES["ref-login"]})
        s,b,store,obs,pop = make_session(store=store)
        self.assertEqual(s.run(broker=b, grant="synthetic-operator-grant").reason, "BROKER_REJECTED")
        self.assertEqual(obs["connections"], [])

    def test_wrong_password_alias_binding(self):
        s,b,store,obs,pop = make_session(password_alias="wrong-alias")
        self.assertEqual(s.run(broker=b, grant="synthetic-operator-grant").reason, "BROKER_REJECTED")
        self.assertEqual(obs["connections"], [])

    def test_wrong_service_binding(self):
        s,b,store,obs,pop = make_session(service="mail-b")
        self.assertEqual(s.run(broker=b, grant="synthetic-operator-grant").reason, "BROKER_REJECTED")
        self.assertEqual(store.calls, [])
        self.assertEqual(obs["connections"], [])

    def test_wrong_target(self):
        s,b,store,obs,pop = make_session(login_target="mail.other.auth.login")
        self.assertEqual(s.run(broker=b, grant="synthetic-operator-grant").reason, "BROKER_REJECTED")
        self.assertEqual(obs["connections"], [])

    def test_auth_rejected(self):
        s,b,_,_,pop = make_session(reject=True)
        self.assertEqual(s.run(broker=b, grant="synthetic-operator-grant"),
                         Pop3AuthReceipt("REJECTED", "PROVIDER_AUTH_REJECTED"))
        self.assertEqual(pop.calls, ["USER", "PASS", "QUIT"])

    def test_network_unavailable(self):
        s,b,_,_,_ = make_session(connect_error=OSError("synthetic network"))
        self.assertEqual(s.run(broker=b, grant="synthetic-operator-grant").reason, "PROVIDER_UNAVAILABLE")

    def test_one_shot_replay_denied(self):
        s,b,store,obs,_ = make_session()
        s.run(broker=b, grant="synthetic-operator-grant")
        self.assertEqual(s.run(broker=b, grant="synthetic-operator-grant").reason, "SESSION_ALREADY_USED")
        self.assertEqual(len(obs["connections"]), 1)

    def test_capture_denied_outside_run(self):
        s,b,_,_,_ = make_session()
        binding=b._binding("mail-a","login")
        with self.assertRaises(ValueError):
            s.accept_login(ResolvedSecret("synthetic"), binding)

    def test_receipt_not_secret_bearing(self):
        s,b,_,_,_ = make_session()
        result=s.run(broker=b, grant="synthetic-operator-grant")
        self.assertEqual(set(result.__dict__) if hasattr(result,"__dict__") else
                         set(result.__dataclass_fields__), {"status","reason"})
        self.assertNotIn(VALUES["ref-password"], repr(result))
        self.assertIsNone(s._login)
        self.assertIsNone(s._password)

    def test_unregistered_mail_host_denied_before_credential_delivery(self):
        with self.assertRaisesRegex(ValueError, "pop3_host_not_registered"):
            Pop3TrustedConfig("acct-a", "mail-a", "other.example.test",
                              frozenset({"pop.ua.fm"}))

    def test_empty_trusted_host_list_denied(self):
        with self.assertRaisesRegex(ValueError, "pop3_host_not_registered"):
            Pop3TrustedConfig("acct-a", "mail-a", "pop.ua.fm", frozenset())

    def test_url_credentials_denied(self):
        with self.assertRaisesRegex(ValueError, "invalid_pop3_hostname"):
            Pop3TrustedConfig("acct-a", "mail-a", "user@pop.ua.fm",
                              frozenset({"user@pop.ua.fm"}))

    def test_nested_run_does_not_consume_extra_grant_or_credentials(self):
        attempted = []
        session = None

        def verify(grant, account_id, action_id):
            attempted.append(session.run(broker=None, grant=grant))
            return True

        session = Pop3AuthSession(CFG, verifier=verify,
                                  connect=lambda *_a, **_kw: (_ for _ in ()).throw(
                                      AssertionError("unexpected POP3 connection")))
        class BlockedBroker:
            def use(self, **kwargs):
                raise ValueError("synthetic blocked")
        result = session.run(broker=BlockedBroker(), grant="synthetic-grant")
        self.assertEqual(result.reason, "BROKER_REJECTED")
        self.assertEqual(len(attempted), 1)
        self.assertEqual(attempted[0].reason, "SESSION_ALREADY_USED")

    def test_invalid_port(self):
        with self.assertRaises(ValueError):
            Pop3TrustedConfig("acct-a","mail-a","pop.ua.fm",frozenset({"pop.ua.fm"}),port=110)


if __name__ == "__main__":
    unittest.main()
