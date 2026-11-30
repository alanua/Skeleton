"""Account-bound POP3 read-only session via canonical CredentialBroker.

This is a source-only trusted factory: the runtime must REGISTER both secret
bindings, service identity, targets and operator-approved read scope separately.
No vault lookup API, arbitrary host, user-controlled secret refs or mail mutation.
"""
from __future__ import annotations

from dataclasses import dataclass
import poplib
import ssl
from typing import Callable

from core.credential_broker import CredentialBroker
from core.secret_store import ResolvedSecret
from core.service_credentials import ServiceCredentialBinding


class RegisteredPop3SessionError(RuntimeError):
    """Fixed public-safe failure code, never includes credential material."""


@dataclass(frozen=True)
class TrustedPop3Endpoint:
    account_ref: str
    service_id: str
    hostname: str
    port: int = 995

    def __post_init__(self):
        # The endpoint is a CODE-OWNED registration, not a request argument.
        if (self.account_ref != "acct:pop3-iua-primary"
            or self.service_id != "mail-pop3-iua"
            or self.hostname != "pop.ua.fm"
            or type(self.port) is not int or self.port != 995):
            raise RegisteredPop3SessionError("POP3_ENDPOINT_NOT_REGISTERED")


class Pop3ReadOnlyConnection:
    """Expose UIDL/TOP only; close underlying transport deterministically."""

    __slots__ = ("_transport", "_closed")

    def __init__(self, transport):
        self._transport = transport
        self._closed = False

    def uidl(self):
        if self._closed:
            raise RegisteredPop3SessionError("POP3_SESSION_CLOSED")
        return self._transport.uidl()

    def top(self, number: int, lines: int):
        if self._closed:
            raise RegisteredPop3SessionError("POP3_SESSION_CLOSED")
        if type(number) is not int or number < 1 or lines != 0:
            raise RegisteredPop3SessionError("POP3_TOP_HEADERS_ONLY")
        return self._transport.top(number, 0)

    def close(self):
        if self._closed:
            return
        self._closed = True
        transport = self._transport
        self._transport = None
        try:
            transport.quit()
        except Exception:
            # Close TCP if QUIT failed, never follow with DELE.
            try:
                transport.close()
            except Exception:
                pass


class RegisteredPop3SessionFactory:
    """Wire targets() to InProcessCredentialAdapter before broker construction.

    A real operator/trusted-runner approval boundary MUST register this factory;
    arbitrary caller construction is not itself an authorization mechanism.
    """

    ACTION = "mail.pop3.readonly"
    ADAPTER = "in_process"

    def __init__(
        self, endpoint: TrustedPop3Endpoint, *,
        connector: Callable[..., object] = poplib.POP3_SSL,
        read_authorization: Callable[[str, str], bool],
    ):
        if not callable(read_authorization):
            raise RegisteredPop3SessionError("POP3_TRUSTED_AUTHORIZATION_MISSING")
        if not isinstance(endpoint, TrustedPop3Endpoint):
            raise RegisteredPop3SessionError("POP3_ENDPOINT_NOT_REGISTERED")
        self.endpoint = endpoint
        self._connector = connector
        self._read_authorization = read_authorization
        self._broker: CredentialBroker | None = None
        self._active = False
        self._login: str | None = None
        self._password: str | None = None

    def bind_broker(self, broker: CredentialBroker):
        if not isinstance(broker, CredentialBroker) or self._broker is not None:
            raise RegisteredPop3SessionError("POP3_BROKER_BINDING_REJECTED")
        self._broker = broker

    def _accept(self, material: ResolvedSecret, binding: ServiceCredentialBinding, field: str):
        expected_target = f"mail.pop3.iua.primary.{field}"
        if (not self._active or binding.service_id != self.endpoint.service_id
            or binding.alias != field or binding.target_id != expected_target
            or binding.action_id != self.ACTION or binding.adapter_id != self.ADAPTER):
            raise RegisteredPop3SessionError("POP3_CREDENTIAL_TARGET_REJECTED")
        # Broker delivers material only to this registered trusted in-process target.
        raw = material.inject({}, "PRIVATE_POP3_MATERIAL").pop("PRIVATE_POP3_MATERIAL")
        if field == "login":
            if self._login is not None:
                raise RegisteredPop3SessionError("POP3_DUPLICATE_CREDENTIAL")
            self._login = raw
        else:
            if self._password is not None:
                raise RegisteredPop3SessionError("POP3_DUPLICATE_CREDENTIAL")
            self._password = raw

    def targets(self):
        return {
            "mail.pop3.iua.primary.login": lambda m,b: self._accept(m,b,"login"),
            "mail.pop3.iua.primary.password": lambda m,b: self._accept(m,b,"password"),
        }

    def __call__(self, account_ref: str) -> Pop3ReadOnlyConnection:
        if account_ref != self.endpoint.account_ref or self._broker is None or self._active:
            raise RegisteredPop3SessionError("POP3_SESSION_SCOPE_DENIED")
        self._active = True
        try:
            # Runtime-owned account/action approval must precede any secret use.
            # Constructor injection alone is not operator identity: production
            # registration must keep the verifier outside untrusted callers.
            try:
                authorized = self._read_authorization(account_ref, self.ACTION) is True
            except Exception:
                authorized = False
            if not authorized:
                raise RegisteredPop3SessionError("POP3_READ_AUTHORIZATION_REQUIRED")
            for field in ("login", "password"):
                try:
                    receipt = self._broker.use(
                        service_id=self.endpoint.service_id, alias=field, action_id=self.ACTION
                    )
                    if receipt.status != "USED":
                        raise RegisteredPop3SessionError("POP3_CREDENTIAL_NOT_AVAILABLE")
                except Exception:
                    raise RegisteredPop3SessionError("POP3_CREDENTIAL_NOT_AVAILABLE") from None
            if not self._login or not self._password:
                raise RegisteredPop3SessionError("POP3_CREDENTIAL_NOT_AVAILABLE")
            try:
                connection = self._connector(
                    self.endpoint.hostname, self.endpoint.port,
                    timeout=12, context=ssl.create_default_context()
                )
            except Exception:
                raise RegisteredPop3SessionError("POP3_TLS_UNAVAILABLE") from None
            try:
                connection.user(self._login)
                connection.pass_(self._password)
                return Pop3ReadOnlyConnection(connection)
            except Exception:
                try:
                    connection.close()
                except Exception:
                    pass
                raise RegisteredPop3SessionError("POP3_AUTH_FAILED_OR_UNAVAILABLE") from None
        finally:
            self._active = False
            self._login = None
            self._password = None
