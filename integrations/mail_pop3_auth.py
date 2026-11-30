"""Source-only, broker-bound, single-attempt POP3 credential canary.

No direct vault access, no mailbox retrieval, no CLI/env secret propagation.
Activation requires a registered trusted operator grant verifier supplied by
the runtime; this module DOES NOT create or authenticate operator grants.
"""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable
import poplib
import ssl

from core.credential_broker import CredentialBroker, CredentialBrokerError, CredentialRequestError
from core.secret_store import ResolvedSecret
from core.service_credentials import ServiceCredentialBinding


@dataclass(frozen=True, slots=True)
class Pop3AuthReceipt:
    status: str
    reason: str


@dataclass(frozen=True, slots=True)
class Pop3TrustedConfig:
    account_id: str
    service_id: str
    hostname: str
    registered_hostnames: frozenset[str]
    login_alias: str = "login"
    password_alias: str = "password"
    port: int = 995

    def __post_init__(self) -> None:
        if not self.account_id or not self.service_id or not self.hostname:
            raise ValueError("missing_trusted_mail_identity")
        if not isinstance(self.port, int) or self.port != 995:
            raise ValueError("unsupported_pop3_port")
        if (self.hostname.strip() != self.hostname or "://" in self.hostname
            or "/" in self.hostname or "@" in self.hostname
            or not self.hostname.isascii() or not self.hostname.islower()):
            raise ValueError("invalid_pop3_hostname")
        if (not isinstance(self.registered_hostnames, frozenset)
            or self.hostname not in self.registered_hostnames):
            raise ValueError("pop3_host_not_registered")


class Pop3AuthSession:
    """Single-use session, with two canonical CredentialBroker trusted callbacks.

    Bind `targets()` at construction of an InProcessCredentialAdapter.
    The broker must carry exact service/alias/action/target registrations.
    The source-only integration does not install such registrations.
    """

    ACTION_ID = "mail.auth"
    ADAPTER_ID = "in_process"

    def __init__(
        self,
        config: Pop3TrustedConfig,
        *,
        verifier: Callable[[object, str, str], bool],
        connect: Callable[..., object] = poplib.POP3_SSL,
    ) -> None:
        self.config = config
        self._verifier = verifier
        self._connect = connect
        self._login: str | None = None
        self._password: str | None = None
        self._used = False
        self._running = False

    def _accept(self, material: ResolvedSecret, binding: ServiceCredentialBinding, field: str) -> None:
        if not self._running:
            raise ValueError("mail_callback_outside_session")
        cfg = self.config
        alias = cfg.login_alias if field == "login" else cfg.password_alias
        target_id = f"mail.{cfg.account_id}.auth.{field}"
        if (binding.service_id != cfg.service_id or binding.alias != alias
            or binding.action_id != self.ACTION_ID
            or binding.adapter_id != self.ADAPTER_ID or binding.target_id != target_id):
            raise ValueError("mail_binding_mismatch")
        if field == "login" and self._login is not None:
            raise ValueError("duplicate_mail_login")
        if field == "password" and self._password is not None:
            raise ValueError("duplicate_mail_password")
        # In-memory dict only; NEVER passed to os.environ, subprocess or logs.
        value = material.inject({}, "SKELETON_IN_MEMORY_CREDENTIAL")["SKELETON_IN_MEMORY_CREDENTIAL"]
        if field == "login":
            self._login = value
        else:
            self._password = value
        # The canonical in-process adapter requires a None callback return.

    def accept_login(self, material: ResolvedSecret, binding: ServiceCredentialBinding) -> None:
        self._accept(material, binding, "login")

    def accept_password(self, material: ResolvedSecret, binding: ServiceCredentialBinding) -> None:
        self._accept(material, binding, "password")

    def targets(self) -> dict[str, Callable[[ResolvedSecret, ServiceCredentialBinding], None]]:
        base = f"mail.{self.config.account_id}.auth"
        return {f"{base}.login": self.accept_login, f"{base}.password": self.accept_password}

    def run(self, *, broker: CredentialBroker, grant: object) -> Pop3AuthReceipt:
        if self._used or self._running:
            return Pop3AuthReceipt("BLOCKED", "SESSION_ALREADY_USED")
        self._used = True
        self._running = True
        cfg = self.config
        try:
            # There is no permissive default; an externally authenticated,
            # account/action-scoped grant is an explicit runtime dependency.
            try:
                granted = self._verifier(grant, cfg.account_id, self.ACTION_ID) is True
            except Exception:
                granted = False
            if not granted:
                return Pop3AuthReceipt("BLOCKED", "AUTHORIZATION_REQUIRED")
            for alias in (cfg.login_alias, cfg.password_alias):
                try:
                    result = broker.use(service_id=cfg.service_id, alias=alias, action_id=self.ACTION_ID)
                except (CredentialBrokerError, ValueError):
                    return Pop3AuthReceipt("BLOCKED", "BROKER_REJECTED")
                if result.status != "USED":
                    return Pop3AuthReceipt("BLOCKED", "BROKER_REJECTED")
            if not self._login or not self._password:
                return Pop3AuthReceipt("BLOCKED", "CREDENTIAL_NOT_DELIVERED")
            try:
                conn = self._connect(
                    cfg.hostname, cfg.port, timeout=12, context=ssl.create_default_context()
                )
                try:
                    conn.user(self._login)
                    conn.pass_(self._password)
                    return Pop3AuthReceipt("AUTHORIZED", "NONE")
                finally:
                    try:
                        conn.quit()
                    except Exception:
                        pass
            except poplib.error_proto:
                return Pop3AuthReceipt("REJECTED", "PROVIDER_AUTH_REJECTED")
            except (OSError, ssl.SSLError):
                return Pop3AuthReceipt("INDETERMINATE", "PROVIDER_UNAVAILABLE")
            except Exception:
                return Pop3AuthReceipt("INDETERMINATE", "PROVIDER_FAILURE")
        finally:
            self._running = False
            self._login = None
            self._password = None
