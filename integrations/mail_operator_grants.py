"""Single-use mail operation authorizations, backed by an isolated private SQLite store.

Does NOT authenticate operators. Only a separate trusted operator issuer may
call issue() after verifying a user action; no public network binding here.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from collections.abc import Callable
from contextlib import contextmanager


_ID = re.compile(r"^[a-z][a-z0-9._:-]{1,95}$")
_ACTIONS = frozenset({"mail.auth", "mail.send", "mail.move", "mail.delete"})


@dataclass(frozen=True, slots=True, repr=False)
class MailOperationGrant:
    token: str

    def __repr__(self) -> str:
        return "<MailOperationGrant redacted>"


class MailGrantError(ValueError):
    pass


class MailGrantStore:
    """Atomic token consumption in private local state, never public receipts."""

    def __init__(self, path: str | Path, *,
                 issuer_verifier: Callable[[object, str, str, str], bool],
                 clock: Callable[[], int] | None = None) -> None:
        if not callable(issuer_verifier):
            raise MailGrantError("trusted_issuer_not_registered")
        self._issuer_verifier = issuer_verifier
        self.path = Path(path)
        self.clock = clock or (lambda: int(time.time()))
        if self.path.is_symlink():
            raise MailGrantError("symlink_database_refused")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name != "nt":
            os.chmod(self.path.parent, 0o700)
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS grants ("
                       "digest TEXT PRIMARY KEY, account_id TEXT NOT NULL, "
                       "action TEXT NOT NULL, resource_digest TEXT NOT NULL, "
                       "expiry INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0)")
        if os.name != "nt":
            os.chmod(self.path, 0o600)

    @contextmanager
    def _connect(self):
        # sqlite3.Connection's own context manager does not close on Windows.
        db = sqlite3.connect(str(self.path), timeout=5)
        try:
            yield db
        finally:
            db.close()

    @staticmethod
    def _validate(account_id: str, action: str, resource_digest: str) -> None:
        if not isinstance(account_id, str) or not _ID.fullmatch(account_id):
            raise MailGrantError("invalid_account")
        if action not in _ACTIONS:
            raise MailGrantError("unsupported_action")
        if not isinstance(resource_digest, str) or not re.fullmatch(r"[a-f0-9]{64}", resource_digest):
            raise MailGrantError("invalid_resource_digest")

    def issue(
        self, *, account_id: str, action: str, resource_digest: str,
        operator_proof: object,
        ttl_seconds: int = 120,
    ) -> MailOperationGrant:
        self._validate(account_id, action, resource_digest)
        if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 600:
            raise MailGrantError("invalid_ttl")
        # The caller cannot supply/replace the configured verifier. The runtime
        # MUST construct this store only in its trusted authenticated issuer.
        try:
            permitted = self._issuer_verifier(operator_proof, account_id, action, resource_digest) is True
        except Exception:
            permitted = False
        if not permitted:
            raise MailGrantError("operator_not_verified")
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO grants VALUES (?,?,?,?,?,0)",
                       (digest, account_id, action, resource_digest, self.clock() + ttl_seconds))
            db.commit()
        return MailOperationGrant(token)

    def consume(self, grant: object, account_id: str, action: str, resource_digest: str) -> bool:
        try:
            self._validate(account_id, action, resource_digest)
        except MailGrantError:
            return False
        if not isinstance(grant, MailOperationGrant):
            return False
        token = grant.token
        if not isinstance(token, str) or len(token) < 40 or len(token) > 128:
            return False
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = self.clock()
            # Permanently burn expired grants; even a rolled-back clock cannot
            # revive one that has already been checked and rejected.
            db.execute("UPDATE grants SET used=1 WHERE digest=? AND expiry<=?",
                       (digest, now))
            cur = db.execute(
                "UPDATE grants SET used=1 WHERE digest=? AND account_id=? "
                "AND action=? AND resource_digest=? AND expiry>? AND used=0",
                (digest, account_id, action, resource_digest, now),
            )
            ok = cur.rowcount == 1
            db.commit()
        return ok

    def verify_pop3_auth(self, grant: object, account_id: str, action: str) -> bool:
        if action != "mail.auth":
            return False
        # No message resource for login; bind to a fixed action digest.
        return self.consume(grant, account_id, action, hashlib.sha256(b"mail.auth.v1").hexdigest())
