"""Public-safe, read-only POP3 canary using Skeleton's existing MailProvider.

The injected factory is for trusted runtime registration only. No credentials,
network setup, or secret references are accepted from an untrusted request.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core.mail_operations import MailOperationError
from core.mail_provider import MailProviderAccount, MailProviderCursor


POP3_READONLY_CANARY_TASK_ID = "mail_pop3_readonly_canary_v1"
_ALLOWED_ACCOUNTS = frozenset({"acct:pop3-iua-primary"})
_FIXED_QUERY = "all"


class Pop3ReadonlyCanaryError(ValueError):
    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


def run_pop3_readonly_canary(
    *,
    account_alias: str,
    provider_factory: Callable[[str], Any],
) -> dict[str, object]:
    """Fetch at most one HEADERS-ONLY envelope; return no private message data."""
    if account_alias not in _ALLOWED_ACCOUNTS:
        raise Pop3ReadonlyCanaryError("POP3_ACCOUNT_ALIAS_NOT_ALLOWED")
    if not callable(provider_factory):
        raise Pop3ReadonlyCanaryError("POP3_REGISTERED_PROVIDER_REQUIRED")
    try:
        provider = provider_factory(account_alias)
        if getattr(provider, "provider", None) != "pop3":
            raise Pop3ReadonlyCanaryError("POP3_PROVIDER_MISMATCH")
        batch = provider.poll(
            MailProviderAccount(
                account_ref=account_alias,
                provider="pop3",
                poll_interval_seconds=300,
                max_messages_per_poll=1,
                query=_FIXED_QUERY,
            ),
            MailProviderCursor(account_ref=account_alias),
            max_messages=1,
        )
        if batch.account_ref != account_alias or batch.provider != "pop3" or len(batch.messages) > 1:
            raise Pop3ReadonlyCanaryError("POP3_READONLY_BOUNDS_VIOLATION")
        if any(getattr(row, "provider", None) != "pop3" for row in batch.messages):
            raise Pop3ReadonlyCanaryError("POP3_READONLY_BOUNDS_VIOLATION")
    except Pop3ReadonlyCanaryError:
        raise
    except MailOperationError as exc:
        raise Pop3ReadonlyCanaryError(_safe_reason(exc.reason_code)) from None
    except Exception:
        raise Pop3ReadonlyCanaryError("POP3_READONLY_PROVIDER_FAILURE") from None
    return {
        "maintenance_task_id": POP3_READONLY_CANARY_TASK_ID,
        "account_alias": account_alias,
        "credential_binding_status": "USED",
        "pop3_readonly_status": "PASS",
        "probed_message_count": len(batch.messages),
        "mutation_attempted": False,
        "content_exposed": False,
        "stable_reason": "OK",
        "success_criteria": "met",
    }


def blocked_pop3_readonly_receipt(*, account_alias: str, reason_code: str) -> dict[str, object]:
    """Explicit redacted denial; no arbitrary exception or account echoed."""
    return {
        "maintenance_task_id": POP3_READONLY_CANARY_TASK_ID,
        "account_alias": account_alias if account_alias in _ALLOWED_ACCOUNTS else "UNREGISTERED",
        "credential_binding_status": "BLOCKED",
        "pop3_readonly_status": "BLOCKED",
        "probed_message_count": 0,
        "mutation_attempted": False,
        "content_exposed": False,
        "stable_reason": _safe_reason(reason_code),
        "success_criteria": "not_met",
    }


def allowed_pop3_canary_accounts() -> tuple[str, ...]:
    return tuple(sorted(_ALLOWED_ACCOUNTS))


def _safe_reason(value: object) -> str:
    allowed = frozenset({
        "POP3_ACCOUNT_ALIAS_NOT_ALLOWED",
        "POP3_REGISTERED_PROVIDER_REQUIRED",
        "POP3_PROVIDER_MISMATCH",
        "POP3_READONLY_BOUNDS_VIOLATION",
        "POP3_UIDL_UNAVAILABLE",
        "POP3_UIDL_INVALID",
        "POP3_TOP_UNAVAILABLE",
        "POP3_TOP_INVALID",
        "POP3_TOP_TOO_LARGE",
        "POP3_HEADERS_INVALID",
        "POP3_AUTH_SESSION_UNAVAILABLE",
        "POP3_READ_ONLY_SESSION_REQUIRED",
        "POP3_READONLY_PROVIDER_FAILURE",
    })
    return value if isinstance(value, str) and value in allowed else "POP3_READONLY_BLOCKED"
