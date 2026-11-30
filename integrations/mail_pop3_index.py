"""Read-only, account-isolated POP3 UIDL inventory and private SQLite index.

This first-stage sync deliberately does NOT fetch, parse, store or disclose
mail bodies, subject lines, senders, recipients or attachments. Production
connection/authentication must be supplied by a registered broker-bound adapter.
"""
from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import sqlite3


_ACCOUNT_RE = re.compile(r"^[a-z][a-z0-9._:-]{1,95}$")
_UIDL_RE = re.compile(rb"^[\x21-\x7e]{1,255}$")
_MAX_MESSAGES = 100000
_MAX_RESPONSE_BYTES = 32000000


class MailIndexError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class InventoryReceipt:
    status: str
    reason: str
    account_id: str
    new_count: int = 0
    known_count: int = 0


class MailUidlIndex:
    """Private, one-account-at-a-time UIDL index.

    No raw remote UIDL is persisted: salted SHA256 prevents leaking user
    provider identifiers in a casually viewed database.
    """

    def __init__(self, path: str | Path, *, salt: bytes) -> None:
        self.path = Path(path)
        if not isinstance(salt, bytes) or len(salt) < 32:
            raise MailIndexError("index_salt_required")
        self._salt = salt
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise MailIndexError("symlink_index_refused")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name != "nt":
            os.chmod(self.path.parent, 0o700)
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS observed_uidls ("
                       "account_id TEXT NOT NULL, uid_hash TEXT NOT NULL, "
                       "PRIMARY KEY (account_id, uid_hash))")
        if os.name != "nt":
            os.chmod(self.path, 0o600)

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(str(self.path), timeout=5)
        try:
            yield db
        finally:
            db.close()

    def _hash(self, account_id: str, uidl: bytes) -> str:
        # Fixed length framing prevents ambiguous account/UIDL concatenations.
        encoded = account_id.encode("ascii")
        return hashlib.sha256(
            self._salt + len(encoded).to_bytes(2, "big") + encoded
            + len(uidl).to_bytes(2, "big") + uidl
        ).hexdigest()

    @staticmethod
    def _parse(lines: object) -> tuple[bytes, ...]:
        if not isinstance(lines, (list, tuple)) or len(lines) > _MAX_MESSAGES:
            raise MailIndexError("invalid_uidl_inventory")
        if sum(len(line) if isinstance(line, bytes) else 0 for line in lines) > _MAX_RESPONSE_BYTES:
            raise MailIndexError("uidl_inventory_too_large")
        seen_nums = set()
        seen_uids = set()
        out: list[bytes] = []
        for line in lines:
            if not isinstance(line, bytes):
                raise MailIndexError("invalid_uidl_line")
            parts = line.split()
            if len(parts) != 2:
                raise MailIndexError("invalid_uidl_line")
            number, uidl = parts
            if (not number.isdigit() or number.startswith(b"0")
                or int(number) < 1 or int(number) > _MAX_MESSAGES
                or not _UIDL_RE.fullmatch(uidl)
                or number in seen_nums or uidl in seen_uids):
                raise MailIndexError("invalid_uidl_or_duplicate")
            seen_nums.add(number)
            seen_uids.add(uidl)
            out.append(uidl)
        return tuple(out)

    def sync_inventory(self, *, account_id: str, session: object,
                       authorized: Callable[[str], bool]) -> InventoryReceipt:
        if not isinstance(account_id, str) or not _ACCOUNT_RE.fullmatch(account_id):
            return InventoryReceipt("BLOCKED", "INVALID_ACCOUNT", "invalid")
        # Caller must provide an independently verified read-only permission.
        try:
            if not callable(authorized) or authorized(account_id) is not True:
                return InventoryReceipt("BLOCKED", "READ_AUTHORIZATION_REQUIRED", account_id)
        except Exception:
            return InventoryReceipt("BLOCKED", "READ_AUTHORIZATION_REQUIRED", account_id)
        if not hasattr(session, "uidl") or not callable(session.uidl):
            return InventoryReceipt("BLOCKED", "READ_ONLY_SESSION_REQUIRED", account_id)
        try:
            response = session.uidl()
            if not isinstance(response, tuple) or len(response) != 3:
                raise MailIndexError("invalid_uidl_response")
            status, lines, _size = response
            if not isinstance(status, bytes) or not status.startswith(b"+OK"):
                raise MailIndexError("uidl_provider_not_ok")
            uidls = self._parse(lines)
        except Exception:
            # Protocol/connection exceptions are never echoed into receipts.
            return InventoryReceipt("INDETERMINATE", "UIDL_UNAVAILABLE_OR_INVALID", account_id)
        values = [(account_id, self._hash(account_id, u)) for u in uidls]
        try:
            with self._connect() as db:
                db.execute("BEGIN IMMEDIATE")
                before = db.execute(
                    "SELECT COUNT(*) FROM observed_uidls WHERE account_id=?", (account_id,)
                ).fetchone()[0]
                db.executemany(
                    "INSERT OR IGNORE INTO observed_uidls(account_id,uid_hash) VALUES (?,?)",
                    values,
                )
                after = db.execute(
                    "SELECT COUNT(*) FROM observed_uidls WHERE account_id=?", (account_id,)
                ).fetchone()[0]
                db.commit()
            return InventoryReceipt("OK", "NONE", account_id, after - before, len(uidls) - (after - before))
        except sqlite3.Error:
            return InventoryReceipt("INDETERMINATE", "PRIVATE_INDEX_UNAVAILABLE", account_id)
