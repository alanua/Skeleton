from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from core.intake_lifecycle import IntakeLifecycleStore, stable_intake_id


@dataclass(frozen=True)
class MailMessageState:
    message_hash: str
    account_ref: str
    status: str
    attempts: int
    first_seen_at: int
    updated_at: int
    last_reason: str


class MailStateStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.lifecycle = IntakeLifecycleStore(db_path)

    def initialize(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS provider_cursors (
                    account_ref TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    cursor_ref TEXT,
                    updated_at INTEGER NOT NULL CHECK(updated_at >= 0)
                );

                CREATE TABLE IF NOT EXISTS message_states (
                    message_hash TEXT PRIMARY KEY,
                    account_ref TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL CHECK(attempts >= 0),
                    first_seen_at INTEGER NOT NULL CHECK(first_seen_at >= 0),
                    updated_at INTEGER NOT NULL CHECK(updated_at >= 0),
                    last_reason TEXT NOT NULL
                );
                """
            )
        self.lifecycle.initialize()

    def resolve_message_hash(self, *, account_ref: str, legacy_message_hash: str) -> str:
        """Use account-qualified identities without replaying old account-owned mail.

        Pre-migration v1 messages are keyed by envelope hash alone. Preserve the
        original key only when its saved owner matches this account, so saved
        lifecycle state and retry counters remain intact. Fresh messages use
        v2 account-qualified keys, preventing cross-mailbox ID collisions.
        """
        legacy = self.get_message(legacy_message_hash)
        if legacy is not None and legacy.account_ref == account_ref:
            return legacy_message_hash
        payload = json.dumps(
            ["mail.message.account.v2", account_ref, legacy_message_hash],
            ensure_ascii=True, separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def get_cursor(self, account_ref: str) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT cursor_ref FROM provider_cursors WHERE account_ref = ?",
                (account_ref,),
            ).fetchone()
            return None if row is None else row[0]

    def update_cursor(
        self, *, account_ref: str, provider: str, cursor_ref: str | None, now: int
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO provider_cursors(account_ref, provider, cursor_ref, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(account_ref) DO UPDATE SET
                    provider = excluded.provider,
                    cursor_ref = excluded.cursor_ref,
                    updated_at = excluded.updated_at
                """,
                (account_ref, provider, cursor_ref, now),
            )

    _PROCESSING_LEASE_SECONDS = 900

    def claim_message(
        self,
        *,
        message_hash: str,
        account_ref: str,
        now: int,
        max_attempts: int,
    ) -> tuple[MailMessageState, bool]:
        if not account_ref or not message_hash or max_attempts < 1:
            raise ValueError("invalid mail claim")
        with self._connect() as connection:
            # SQLite's deferred transaction would let competing workers both
            # SELECT an unclaimed message before either writes. Reserve the
            # writer slot before the read; never retry an active lease.
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM message_states WHERE message_hash = ?",
                (message_hash,),
            ).fetchone()
            if row is None:
                connection.execute(
                    """
                    INSERT INTO message_states(
                        message_hash, account_ref, status, attempts,
                        first_seen_at, updated_at, last_reason
                    ) VALUES (?, ?, 'processing', 1, ?, ?, 'PROCESSING')
                    """,
                    (message_hash, account_ref, now, now),
                )
                return (
                    MailMessageState(message_hash, account_ref, "processing", 1, now, now, "PROCESSING"),
                    True,
                )
            state = self._message_state(row)
            if state.account_ref != account_ref:
                # A legacy hash must never grant a different mailbox access
                # to its state or cause another account to be deduplicated.
                return state, False
            if state.status in {"done", "ignored", "needs_operator"}:
                return state, False
            if state.status == "processing":
                if now < state.updated_at + self._PROCESSING_LEASE_SECONDS:
                    return state, False
                # A lease expiring is not proof the old worker has stopped.
                # Never auto-claim an in-flight message again: route recovery
                # to operator review to avoid concurrent mailbox processing.
                connection.execute(
                    """
                    UPDATE message_states
                       SET status = 'needs_operator',
                           updated_at = ?,
                           last_reason = 'MAIL_PROCESSING_LEASE_EXPIRED'
                     WHERE message_hash = ? AND account_ref = ?
                    """,
                    (now, message_hash, account_ref),
                )
                exhausted = MailMessageState(
                    message_hash, account_ref, "needs_operator",
                    state.attempts, state.first_seen_at, now,
                    "MAIL_PROCESSING_LEASE_EXPIRED",
                )
            elif state.attempts >= max_attempts:
                connection.execute(
                    """
                    UPDATE message_states
                       SET status = 'needs_operator',
                           updated_at = ?,
                           last_reason = 'MAIL_RETRY_LIMIT_EXHAUSTED'
                     WHERE message_hash = ? AND account_ref = ?
                    """,
                    (now, message_hash, account_ref),
                )
                exhausted = MailMessageState(
                    message_hash, account_ref, "needs_operator",
                    state.attempts, state.first_seen_at, now, "MAIL_RETRY_LIMIT_EXHAUSTED",
                )
            else:
                connection.execute(
                    """
                    UPDATE message_states
                       SET status = 'processing',
                           attempts = attempts + 1,
                           updated_at = ?,
                           last_reason = 'PROCESSING'
                     WHERE message_hash = ? AND account_ref = ?
                    """,
                    (now, message_hash, account_ref),
                )
                return (
                    MailMessageState(
                        message_hash, account_ref, "processing",
                        state.attempts + 1, state.first_seen_at, now, "PROCESSING",
                    ),
                    True,
                )
        # Lifecycle writes take a separate SQLite connection. They must occur
        # only after the claim transaction has committed.
        self.record_lifecycle(
            message_hash=message_hash, account_ref=account_ref,
            state="BLOCKED", blocker_reason=exhausted.last_reason,
            next_action="operator_review_action_required_mail", now=now,
        )
        return exhausted, False

    def record_lifecycle(
        self,
        *,
        message_hash: str,
        account_ref: str,
        state: str,
        blocker_reason: str,
        next_action: str,
        provenance_refs: tuple[str, ...] = (),
        canonical_ref: str | None = None,
        record_ref: str | None = None,
        now: int,
    ) -> dict[str, Any]:
        item = self.lifecycle.record(
            item_kind="mail",
            source_ref=account_ref,
            source_hash=message_hash,
            state=state,
            blocker_reason=blocker_reason,
            next_action=next_action,
            provenance_refs=provenance_refs or (f"mail:{message_hash[:24]}",),
            canonical_ref=canonical_ref,
            record_ref=record_ref,
            now=now,
        )
        return item.public_mapping()

    def record_account_blocked(
        self,
        *,
        account_ref: str,
        reason: str,
        next_action: str,
        now: int,
    ) -> dict[str, Any]:
        import hashlib

        digest = hashlib.sha256(account_ref.encode("utf-8")).hexdigest()
        item = self.lifecycle.record(
            item_kind="mail",
            source_ref=account_ref,
            source_hash=digest,
            state="BLOCKED",
            blocker_reason=reason,
            next_action=next_action,
            provenance_refs=(f"mail-account:{digest[:24]}",),
            now=now,
        )
        return item.public_mapping()

    def record_account_resumed(self, *, account_ref: str, now: int) -> dict[str, Any] | None:
        import hashlib

        digest = hashlib.sha256(account_ref.encode("utf-8")).hexdigest()
        intake_id = stable_intake_id(item_kind="mail", source_ref=account_ref, source_hash=digest)
        if self.lifecycle.get(intake_id) is None:
            return None
        item = self.lifecycle.record(
            item_kind="mail",
            source_ref=account_ref,
            source_hash=digest,
            state="DONE",
            blocker_reason="COMPLETED",
            next_action="none",
            provenance_refs=(f"mail-account:{digest[:24]}",),
            now=now,
        )
        return item.public_mapping()

    def pending_lifecycle_work(self, *, limit: int = 100) -> list[dict[str, Any]]:
        return self.lifecycle.pending_work(item_kind="mail", limit=limit)

    def mark_message(self, *, message_hash: str, status: str, reason: str, now: int) -> None:
        if status not in {"done", "ignored", "failed", "needs_operator"}:
            raise ValueError("invalid mail message status")
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE message_states
                   SET status = ?, updated_at = ?, last_reason = ?
                 WHERE message_hash = ?
                """,
                (status, now, reason, message_hash),
            )
        lifecycle_state = {
            "done": "DONE",
            "ignored": "DONE",
            "failed": "DEFERRED",
            "needs_operator": "BLOCKED",
        }[status]
        next_action = {
            "done": "none",
            "ignored": "none",
            "failed": "resume_mail_processing_after_backoff",
            "needs_operator": "operator_review_action_required_mail",
        }[status]
        self.record_lifecycle(
            message_hash=message_hash,
            account_ref=self.get_message(message_hash).account_ref if self.get_message(message_hash) else "acct:unknown",
            state=lifecycle_state,
            blocker_reason=reason,
            next_action=next_action,
            now=now,
        )

    def get_message(self, message_hash: str) -> MailMessageState | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM message_states WHERE message_hash = ?",
                (message_hash,),
            ).fetchone()
            return None if row is None else self._message_state(row)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def _message_state(row: Any) -> MailMessageState:
        return MailMessageState(
            message_hash=str(row["message_hash"]),
            account_ref=str(row["account_ref"]),
            status=str(row["status"]),
            attempts=int(row["attempts"]),
            first_seen_at=int(row["first_seen_at"]),
            updated_at=int(row["updated_at"]),
            last_reason=str(row["last_reason"]),
        )
