"""Provider-neutral, fail-closed account and capability model for Skeleton mail.

Source-only contract. Does not connect to real mailboxes or resolve credentials.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from collections.abc import Mapping
import re


_ID = re.compile(r"^[a-z][a-z0-9._:-]{1,95}$")


class MailContractError(ValueError):
    pass


class MailProtocol(str, Enum):
    POP3 = "pop3"
    IMAP = "imap"
    API = "api"


class MailAction(str, Enum):
    AUTH = "auth"
    SYNC = "sync"
    READ = "read"
    SEARCH = "search"
    DRAFT = "draft"
    SEND = "send"
    MOVE = "move"
    DELETE = "delete"


class Scope(str, Enum):
    REMOTE = "remote"
    LOCAL = "local"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class MailProvider:
    provider_id: str
    incoming: MailProtocol
    outgoing_supported: bool
    secure_transport: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.provider_id, str) or not _ID.fullmatch(self.provider_id):
            raise MailContractError("invalid_provider_id")
        if not isinstance(self.incoming, MailProtocol):
            raise MailContractError("invalid_incoming_protocol")
        if not isinstance(self.outgoing_supported, bool) or not isinstance(self.secure_transport, bool):
            raise MailContractError("invalid_provider_flags")

    def scope(self, action: MailAction) -> Scope:
        if not self.secure_transport:
            return Scope.UNSUPPORTED
        if action is MailAction.AUTH:
            return Scope.REMOTE
        if action in (MailAction.DRAFT, MailAction.SEARCH):
            return Scope.LOCAL if self.incoming is MailProtocol.POP3 else Scope.REMOTE
        if action in (MailAction.READ, MailAction.SYNC):
            return Scope.REMOTE
        if action is MailAction.SEND:
            return Scope.REMOTE if self.outgoing_supported else Scope.UNSUPPORTED
        if action in (MailAction.MOVE, MailAction.DELETE):
            return Scope.UNSUPPORTED if self.incoming is MailProtocol.POP3 else Scope.REMOTE
        return Scope.UNSUPPORTED


@dataclass(frozen=True, slots=True)
class MailAccount:
    account_id: str
    provider_id: str
    enabled: bool = True
    credential_bound: bool = False
    auth_verified: bool = False

    def __post_init__(self) -> None:
        if any(not isinstance(s, str) or not _ID.fullmatch(s)
               for s in (self.account_id, self.provider_id)):
            raise MailContractError("invalid_account_identity")
        if not all(isinstance(v, bool) for v in
                   (self.enabled, self.credential_bound, self.auth_verified)):
            raise MailContractError("invalid_account_flags")


@dataclass(frozen=True, slots=True)
class MailDecision:
    status: str
    reason: str
    scope: Scope = Scope.UNSUPPORTED

    @property
    def allowed(self) -> bool:
        return self.status == "ALLOW"


class MailRegistry:
    """No passwords, login addresses, opaque secret refs or message payloads stored."""

    def __init__(self, providers: Mapping[str, MailProvider],
                 accounts: Mapping[str, MailAccount]) -> None:
        self.providers = dict(providers)
        self.accounts = dict(accounts)
        for key, provider in self.providers.items():
            if key != provider.provider_id:
                raise MailContractError("provider_registry_mismatch")
        for key, account in self.accounts.items():
            if key != account.account_id or account.provider_id not in self.providers:
                raise MailContractError("account_registry_mismatch")

    def decide(self, *, account_id: str, action: MailAction,
               target_account_id: str | None = None) -> MailDecision:
        if not isinstance(action, MailAction):
            return MailDecision("DENY", "UNKNOWN_ACTION")
        account = self.accounts.get(account_id)
        if account is None:
            return MailDecision("DENY", "UNKNOWN_ACCOUNT")
        if not account.enabled:
            return MailDecision("DENY", "ACCOUNT_DISABLED")
        if target_account_id is not None and target_account_id != account_id:
            return MailDecision("DENY", "CROSS_ACCOUNT_DENIED")
        if not account.credential_bound:
            return MailDecision("DENY", "CREDENTIAL_NOT_BOUND")
        scope = self.providers[account.provider_id].scope(action)
        if scope is Scope.UNSUPPORTED:
            return MailDecision("DENY", "PROVIDER_UNSUPPORTED")
        if action is not MailAction.AUTH and not account.auth_verified:
            return MailDecision("DENY", "AUTH_NOT_VERIFIED")
        if action in (MailAction.SEND, MailAction.MOVE, MailAction.DELETE):
            # Destructive or external operations are NEVER permitted by a
            # capability query, even when the provider supports them. A
            # separately registered action executor must atomically consume
            # the correct one-time account/action/resource-bound grant.
            return MailDecision("DENY", "TRUSTED_ACTION_EXECUTOR_REQUIRED", scope)
        return MailDecision("ALLOW", "NONE", scope)
