"""Fixed UA.FM POP3 registration using the existing canonical CredentialBroker.

Production requires three independent systemd credentials:
- bitwarden-access-token (a mail-worker-scoped Bitwarden token)
- skeleton-secret-reference-index (exactly registered mail login/password)
- mail-pop3-read-approval (an operator-issued exact-scope grant)

No environment-supplied mailbox, hostname, vault enumeration or raw credential.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from adapters.pop3_broker_session import (
    RegisteredPop3SessionFactory, TrustedPop3Endpoint,
)
from adapters.pop3_mail_provider import Pop3MailProvider
from core.credential_broker import CredentialBroker, InProcessCredentialAdapter
from core.secret_reference import registered_bitwarden_reference_from_systemd_index
from core.secret_store import SecretResolutionContext
from core.service_credentials import ServiceCredentialBinding, ServiceCredentialCatalog
from integrations.bitwarden_secret_store import BwsCliSecretsManagerStore

_ACCOUNT = "acct:pop3-iua-primary"
_SERVICE = "mail-pop3-iua"
_ACTION = "mail.pop3.readonly"
_APPROVAL_CREDENTIAL = "mail-pop3-read-approval"


class Pop3RegistrationBlocked(RuntimeError):
    """Fixed public-safe error; never render any secret or private reference."""


def _credential_text(env: Mapping[str, str], name: str) -> str:
    directory = env.get("CREDENTIALS_DIRECTORY", "")
    if not directory or not Path(directory).is_absolute():
        raise Pop3RegistrationBlocked("POP3_TRUSTED_SYSTEMD_CREDENTIALS_REQUIRED")
    path = Path(directory) / name
    try:
        # Never accept arbitrary config/env paths or credential symlinks.
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 512:
            raise OSError("credential unavailable")
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        raise Pop3RegistrationBlocked("POP3_READ_APPROVAL_MISSING") from None


def build_registered_pop3_provider(
    *,
    account_ref: str,
    authority_environment: Mapping[str, str],
    namespace_key: bytes | None = None,
):
    if account_ref != _ACCOUNT:
        raise Pop3RegistrationBlocked("POP3_ACCOUNT_NOT_REGISTERED")

    # The approval cannot be synthesized from a caller-owned boolean or query.
    grant = _credential_text(authority_environment, _APPROVAL_CREDENTIAL)
    if grant != f"{_ACCOUNT}:{_ACTION}":
        raise Pop3RegistrationBlocked("POP3_READ_APPROVAL_DENIED")

    if namespace_key is None:
        directory = authority_environment.get("CREDENTIALS_DIRECTORY", "")
        if not directory or not Path(directory).is_absolute():
            raise Pop3RegistrationBlocked("POP3_NAMESPACE_KEY_REQUIRED")
        path = Path(directory) / "mail-pop3-namespace-key"
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size != 64:
                raise OSError("invalid namespace key")
            namespace_key = bytes.fromhex(path.read_text(encoding="ascii").strip())
        except (OSError, ValueError, UnicodeError):
            raise Pop3RegistrationBlocked("POP3_NAMESPACE_KEY_REQUIRED") from None
    if len(namespace_key) < 32:
        raise Pop3RegistrationBlocked("POP3_NAMESPACE_KEY_REQUIRED")

    context = SecretResolutionContext(
        machine_identity="hetzner-agent-runner-1",
        audience="mail-pop3-iua-readonly",
        task_kind="mail_poll",
    )
    bindings = []
    for field in ("login", "password"):
        try:
            ref = registered_bitwarden_reference_from_systemd_index(
                authority_environment,
                service_id=_SERVICE,
                alias=field,
                bootstrap_required=True,
            )
        except Exception:
            raise Pop3RegistrationBlocked("POP3_REFERENCE_REGISTRATION_MISSING") from None
        bindings.append(ServiceCredentialBinding(
            service_id=_SERVICE,
            alias=field,
            reference=ref,
            context=context,
            action_id=_ACTION,
            adapter_id="in_process",
            target_id=f"mail.pop3.iua.primary.{field}",
        ))

    factory = RegisteredPop3SessionFactory(
        TrustedPop3Endpoint(
            account_ref=_ACCOUNT, service_id=_SERVICE, hostname="pop.ua.fm"
        ),
        read_authorization=lambda account, action: (
            account == _ACCOUNT and action == _ACTION
            and _credential_text(authority_environment, _APPROVAL_CREDENTIAL)
            == f"{_ACCOUNT}:{_ACTION}"
        ),
    )
    try:
        broker = CredentialBroker(
            catalog=ServiceCredentialCatalog(bindings),
            stores={"bitwarden": BwsCliSecretsManagerStore.from_systemd_credentials(
                authority_environment, server_url="https://vault.bitwarden.eu"
            )},
            adapters={"in_process": InProcessCredentialAdapter(factory.targets())},
            runtime_contexts={_SERVICE: context},
        )
        factory.bind_broker(broker)
    except Exception:
        raise Pop3RegistrationBlocked("POP3_TRUSTED_BROKER_UNAVAILABLE") from None

    return Pop3MailProvider(
        session_factory=factory,
        allowed_account_refs=frozenset({_ACCOUNT}),
        namespace_key=namespace_key,
    )
