"""Durable, fail-closed trusted-device recovery for the protected EXO service.

This module contains no HTTP server and no HA/calendar operation.  An existing
protected handler may call it only *after* its normal Origin, session and CSRF
checks.  Tokens returned here belong only in Secure, HttpOnly, SameSite=Strict
cookies; they must never be returned in JSON or placed in URLs.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional


class TrustedDeviceError(ValueError):
    """A stable, public-safe rejection reason."""


@dataclass(frozen=True)
class SessionResult:
    session_id: str
    expires_at: int


class TrustedDeviceStore:
    """SQLite-backed grants, challenges and short rolling sessions.

    ``secure_channel`` must describe the request observed by the protected
    service itself (or a strictly configured trusted TLS proxy), never a
    client-provided header.  Device labels are cosmetic and confer no trust.
    """

    def __init__(
        self,
        path: Path,
        *,
        origin: str,
        clock: Callable[[], float] = time.time,
        session_ttl: int = 15 * 60,
        activity_window: int = 5 * 60,
        grant_ttl: int = 30 * 24 * 60 * 60,
        challenge_ttl: int = 2 * 60,
    ) -> None:
        if not origin.startswith("https://"):
            # HTTP remains usable for ordinary authenticated rolling renewal,
            # but durable bearer material must not be activated there.
            self._durable_enrollment_supported = False
        else:
            self._durable_enrollment_supported = True
        self.path, self.origin, self.clock = Path(path), origin.rstrip("/"), clock
        self.session_ttl, self.activity_window = session_ttl, activity_window
        self.grant_ttl, self.challenge_ttl = grant_ttl, challenge_ttl
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def _initialize(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS enrollments(
                  id TEXT PRIMARY KEY, label TEXT NOT NULL, token_hash BLOB NOT NULL UNIQUE,
                  created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
                  revoked_at INTEGER, last_used_at INTEGER);
                CREATE TABLE IF NOT EXISTS sessions(
                  id TEXT PRIMARY KEY, enrollment_id TEXT, created_at INTEGER NOT NULL,
                  expires_at INTEGER NOT NULL, revoked_at INTEGER,
                  FOREIGN KEY(enrollment_id) REFERENCES enrollments(id));
                CREATE TABLE IF NOT EXISTS challenges(
                  id TEXT PRIMARY KEY, challenge_hash BLOB NOT NULL UNIQUE,
                  enrollment_id TEXT, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
                  consumed_at INTEGER, session_id TEXT,
                  FOREIGN KEY(enrollment_id) REFERENCES enrollments(id));
                """
            )

    @staticmethod
    def _hash(value: str) -> bytes:
        return hashlib.sha256(value.encode("utf-8")).digest()

    def _now(self) -> int:
        return int(self.clock())

    def _same_origin(self, request_origin: str) -> None:
        if not request_origin or not hmac.compare_digest(request_origin.rstrip("/"), self.origin):
            raise TrustedDeviceError("origin_required")

    def enroll(
        self,
        *,
        label: str,
        request_origin: str,
        secure_channel: bool,
        operator_session_valid: bool,
        operator_reauthenticated: bool,
    ) -> tuple[str, str, int]:
        """Create a revocable grant after an explicit, recent operator action."""
        self._same_origin(request_origin)
        if not self._durable_enrollment_supported or not secure_channel:
            raise TrustedDeviceError("secure_enrollment_unavailable")
        if not operator_session_valid or not operator_reauthenticated:
            raise TrustedDeviceError("operator_reenrollment_required")
        clean_label = " ".join(label.split())[:80]
        if not clean_label:
            raise TrustedDeviceError("device_label_required")
        now, enrollment_id, token = self._now(), secrets.token_urlsafe(18), secrets.token_urlsafe(32)
        expires = now + self.grant_ttl
        with self._connect() as db:
            db.execute(
                "INSERT INTO enrollments VALUES(?,?,?,?,?,?,?)",
                (enrollment_id, clean_label, self._hash(token), now, expires, None, None),
            )
        return enrollment_id, token, expires

    def _valid_enrollment(self, db: sqlite3.Connection, token: str, now: int) -> Optional[sqlite3.Row]:
        if not token:
            return None
        row = db.execute("SELECT * FROM enrollments WHERE token_hash=?", (self._hash(token),)).fetchone()
        if row is None or row["revoked_at"] is not None or row["expires_at"] <= now:
            return None
        return row

    def issue_challenge(self, *, grant_token: str = "") -> str:
        """Issue display data; a pending challenge alone carries no authority."""
        now, raw, challenge_id = self._now(), secrets.token_urlsafe(18), secrets.token_urlsafe(12)
        with self._connect() as db:
            enrollment = self._valid_enrollment(db, grant_token, now)
            bound = enrollment["id"] if enrollment is not None else None
            db.execute(
                "INSERT INTO challenges VALUES(?,?,?,?,?,?,?)",
                (challenge_id, self._hash(raw), bound, now, now + self.challenge_ttl, None, None),
            )
        return raw

    def recover(
        self,
        *,
        challenge: str,
        grant_token: str,
        request_origin: str,
        secure_channel: bool,
    ) -> SessionResult:
        """Atomically consume the unique challenge bound to this enrollment."""
        self._same_origin(request_origin)
        if not self._durable_enrollment_supported or not secure_channel:
            raise TrustedDeviceError("secure_recovery_unavailable")
        now, session_id = self._now(), secrets.token_urlsafe(24)
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            enrollment = self._valid_enrollment(db, grant_token, now)
            challenge_row = db.execute(
                "SELECT * FROM challenges WHERE challenge_hash=?", (self._hash(challenge),)
            ).fetchone()
            if enrollment is None:
                db.rollback(); raise TrustedDeviceError("operator_reenrollment_required")
            if (
                challenge_row is None
                or challenge_row["consumed_at"] is not None
                or challenge_row["expires_at"] <= now
                or challenge_row["enrollment_id"] is None
                or not hmac.compare_digest(challenge_row["enrollment_id"], enrollment["id"])
            ):
                db.rollback(); raise TrustedDeviceError("challenge_invalid_or_expired")
            expires = now + self.session_ttl
            db.execute("INSERT INTO sessions VALUES(?,?,?,?,?)", (session_id, enrollment["id"], now, expires, None))
            changed = db.execute(
                "UPDATE challenges SET consumed_at=?,session_id=? WHERE id=? AND consumed_at IS NULL",
                (now, session_id, challenge_row["id"]),
            ).rowcount
            if changed != 1:
                db.rollback(); raise TrustedDeviceError("challenge_already_used")
            db.execute("UPDATE enrollments SET last_used_at=? WHERE id=?", (now, enrollment["id"]))
            db.commit()
        return SessionResult(session_id, expires)

    def renew_session(self, *, session_id: str, request_origin: str) -> SessionResult:
        """Slide a currently valid session only near expiry; no grant is needed."""
        self._same_origin(request_origin)
        now = self._now()
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            if row is None or row["revoked_at"] is not None or row["expires_at"] <= now:
                db.rollback(); raise TrustedDeviceError("session_invalid_or_expired")
            expires = row["expires_at"]
            if expires - now <= self.activity_window:
                expires = now + self.session_ttl
                db.execute("UPDATE sessions SET expires_at=? WHERE id=?", (expires, session_id))
            db.commit()
        return SessionResult(session_id, expires)

    def revoke(self, *, enrollment_id: str, request_origin: str, operator_session_valid: bool) -> None:
        self._same_origin(request_origin)
        if not operator_session_valid:
            raise TrustedDeviceError("operator_authentication_required")
        now = self._now()
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "UPDATE enrollments SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (now, enrollment_id)
            ).rowcount
            if changed != 1:
                db.rollback(); raise TrustedDeviceError("enrollment_not_found")
            db.execute("UPDATE sessions SET revoked_at=? WHERE enrollment_id=? AND revoked_at IS NULL", (now, enrollment_id))
            db.execute("DELETE FROM challenges WHERE enrollment_id=? AND consumed_at IS NULL", (enrollment_id,))
            db.commit()
