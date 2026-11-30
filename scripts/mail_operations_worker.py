#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

_SCRIPT_ROOT = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPT_ROOT if (_SCRIPT_ROOT / "core").is_dir() else _SCRIPT_ROOT.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from adapters.gmail_mail_provider import build_registered_gmail_provider
from core.mail_provider import MailProvider, MailProviderAccount, StaticMailProvider
from core.mail_operations import MailOperationError
from core.mail_runtime import MailRuntime, build_mail_dispatcher
from core.mail_state import MailStateStore
from core.scheduler_engine import SchedulerEngine, SchedulerEngineConfig
from core.scheduler_store import SchedulerStore
from integrations.mail_scheduler import build_mail_poll_schedule


class _AccountProviderRouter:
    """One runtime/provider key, account-scoped underlying providers.

    Authenticated accounts are registered in a code-reviewed account catalog.
    A scheduled task cannot manufacture a different account configuration.
    """

    def __init__(
        self, provider: str, accounts: dict[str, MailProviderAccount], fixture: Path | None
    ) -> None:
        self.provider = provider
        self._accounts = accounts
        self._fixture = fixture

    def poll(self, account, cursor, *, max_messages):
        expected = self._accounts.get(account.account_ref)
        if expected is None or expected.to_mapping() != account.to_mapping():
            raise MailOperationError("MAIL_ACCOUNT_NOT_REGISTERED", "unregistered account")
        return _provider(account, self._fixture).poll(
            account, cursor, max_messages=max_messages
        )


def _load_accounts(path: Path) -> tuple[MailProviderAccount, ...]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    candidates = raw if isinstance(raw, list) else raw.get("accounts") if isinstance(raw, dict) and "accounts" in raw else [raw]
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 32:
        raise ValueError("MAIL_ACCOUNTS_INVALID")
    accounts = tuple(MailProviderAccount.from_mapping(x) for x in candidates)
    if len({x.account_ref for x in accounts}) != len(accounts):
        raise ValueError("MAIL_DUPLICATE_ACCOUNT")
    if any(x.provider == "static" for x in accounts):
        # Offline fixture mode only; never allow a real timer to use a
        # static account with no explicit test fixture.
        raise ValueError("MAIL_STATIC_ACCOUNT_NOT_ALLOWED")
    return accounts


def _providers(accounts: tuple[MailProviderAccount, ...], fixture: Path | None):
    providers = {}
    for provider in {account.provider for account in accounts}:
        bound = {account.account_ref: account for account in accounts if account.provider == provider}
        providers[provider] = _AccountProviderRouter(provider, bound, fixture)
    return providers


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Skeleton Mail Operations worker")
    parser.add_argument("--scheduler-db", default="/var/lib/skeleton/scheduler/scheduler.sqlite3")
    parser.add_argument("--mail-state-db", default="/var/lib/skeleton/mail/mail.sqlite3")
    parser.add_argument("--account", type=Path, required=True)
    parser.add_argument("--provider-fixture", type=Path)
    parser.add_argument("--now", type=int)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("register")
    tick = subparsers.add_parser("tick")
    tick.add_argument("--max-dispatches", type=int, default=8)
    return parser


def main() -> int:
    args = _parser().parse_args()
    now = int(time.time()) if args.now is None else args.now
    try:
        accounts = _load_accounts(args.account)
        scheduler_store = SchedulerStore(args.scheduler_db)
        scheduler_store.initialize()
        if args.command == "register":
            outcomes = []
            for account in accounts:
                schedule = build_mail_poll_schedule(account)
                record, created = scheduler_store.register(schedule, now=now, enabled=True)
                outcomes.append({
                    "schedule_id": record.spec.schedule_id,
                    "status": "REGISTERED" if created else "REPLAY",
                    "version": record.version,
                })
            receipt = {
                "schema": "skeleton.mail_worker_registration_receipt.v1",
                "status": "REGISTERED",
                "accounts_registered": len(outcomes),
                "schedule_receipts": outcomes,
                "public_safe": True,
                "private_payloads_included": False,
                "external_side_effects_executed": False,
            }
        else:
            runtime = MailRuntime(
                state_store=MailStateStore(args.mail_state_db),
                providers=_providers(accounts, args.provider_fixture),
                clock=lambda: now,
            )
            config = SchedulerEngineConfig(max_dispatches_per_tick=args.max_dispatches)
            receipt = SchedulerEngine(scheduler_store, config).tick(
                now=now,
                dispatcher=build_mail_dispatcher(runtime),
            )
        print(json.dumps(receipt, ensure_ascii=True, sort_keys=True, separators=(",", ":")))
        return 0
    except Exception as exc:
        reason = getattr(exc, "reason_code", None) or exc.__class__.__name__
        print(
            json.dumps(
                {
                    "schema": "skeleton.mail_worker_error_receipt.v1",
                    "status": "BLOCKED",
                    "reason": reason,
                    "public_safe": True,
                    "private_payloads_included": False,
                    "external_side_effects_executed": False,
                },
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 2


def _provider(account: MailProviderAccount, fixture: Path | None) -> MailProvider:
    if fixture is not None:
        raw = json.loads(fixture.read_text(encoding="utf-8"))
        messages = raw.get("messages", raw) if isinstance(raw, dict) else raw
        return StaticMailProvider(messages)
    if account.provider == "gmail":
        return build_registered_gmail_provider(
            account_ref=account.account_ref,
            authority_environment=os.environ,
        )
    if account.provider == "static":
        return StaticMailProvider(())
    if account.provider == "pop3":
        # The provider implementation exists, but live credential/runtime
        # registration is an independent protected operator gate.
        raise MailOperationError(
            "POP3_TRUSTED_BINDING_REQUIRED",
            "POP3 registered credentials and operator approval required",
        )
    raise ValueError("MAIL_PROVIDER_NOT_CONFIGURED")


if __name__ == "__main__":
    raise SystemExit(main())
