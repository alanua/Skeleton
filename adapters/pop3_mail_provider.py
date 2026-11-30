"""Read-only POP3 adapter for Skeleton's EXISTING MailProvider/MailRuntime.

Authentication and POP3 session ownership belong to a separately registered,
trusted CredentialBroker consumer. No vault lookup, send, delete or local DB.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import timezone
from email.header import decode_header, make_header
from email.parser import BytesHeaderParser
from email.policy import default
from email.utils import parsedate_to_datetime
import hashlib
import re
from typing import Protocol

from core.mail_operations import MailEnvelope, MailOperationError
from core.mail_provider import MailProviderAccount, MailProviderBatch, MailProviderCursor


class ReadOnlyPop3Session(Protocol):
    def uidl(self) -> tuple[bytes, list[bytes], int]: ...
    def top(self, which: int, howmuch: int) -> tuple[bytes, list[bytes], int]: ...


class Pop3MailProvider:
    """Plug into MailRuntime(providers={'pop3': provider}); no parallel state."""

    provider = "pop3"
    _MAX_UIDLS = 100000
    _MAX_LINES_BYTES = 32000000
    _MAX_HEADER_BYTES = 65536
    _UIDL_PATTERN = re.compile(rb"^[\x21-\x7e]{1,255}$")

    def __init__(
        self,
        *,
        session_factory: Callable[[str], ReadOnlyPop3Session],
        allowed_account_refs: frozenset[str],
        namespace_key: bytes,
    ) -> None:
        if not callable(session_factory) or not isinstance(allowed_account_refs, frozenset) or not allowed_account_refs:
            raise ValueError("pop3_trusted_session_registration_required")
        if not isinstance(namespace_key, bytes) or len(namespace_key) < 32:
            raise ValueError("pop3_private_namespace_key_required")
        self._factory = session_factory
        self._accounts = allowed_account_refs
        self._namespace_key = namespace_key

    def _ref(self, account_ref: str, uidl: bytes) -> str:
        # Distinguish providers/accounts even when remote UIDLs are equal.
        return "pop3:" + hashlib.sha256(
            self._namespace_key
            + len(account_ref).to_bytes(2, "big") + account_ref.encode("utf-8")
            + len(uidl).to_bytes(2, "big") + uidl
        ).hexdigest()

    def _uidls(self, session: ReadOnlyPop3Session, account_ref: str) -> list[tuple[int, str]]:
        try:
            response = session.uidl()
        except Exception:
            raise MailOperationError("POP3_UIDL_UNAVAILABLE", "read-only UIDL unavailable") from None
        if not isinstance(response, tuple) or len(response) != 3 or not isinstance(response[0], bytes) or not response[0].startswith(b"+OK"):
            raise MailOperationError("POP3_UIDL_INVALID", "invalid UIDL response")
        raw = response[1]
        if not isinstance(raw, (tuple, list)) or len(raw) > self._MAX_UIDLS:
            raise MailOperationError("POP3_UIDL_INVALID", "invalid UIDL inventory")
        if any(not isinstance(line, bytes) for line in raw) or sum(map(len, raw)) > self._MAX_LINES_BYTES:
            raise MailOperationError("POP3_UIDL_INVALID", "invalid UIDL inventory")
        seen_nums: set[int] = set()
        seen_ids: set[bytes] = set()
        entries: list[tuple[int, str]] = []
        for line in raw:
            parts = line.split()
            if len(parts) != 2 or not parts[0].isdigit() or parts[0].startswith(b"0") or not self._UIDL_PATTERN.fullmatch(parts[1]):
                raise MailOperationError("POP3_UIDL_INVALID", "invalid UIDL entry")
            number = int(parts[0])
            if not 1 <= number <= self._MAX_UIDLS or number in seen_nums or parts[1] in seen_ids:
                raise MailOperationError("POP3_UIDL_INVALID", "duplicate or invalid UIDL")
            seen_nums.add(number)
            seen_ids.add(parts[1])
            entries.append((number, self._ref(account_ref, parts[1])))
        return entries

    @staticmethod
    def _decode_header(raw: str) -> str:
        try:
            return str(make_header(decode_header(raw)))
        except Exception:
            return ""

    def _message(self, session: ReadOnlyPop3Session, number: int, message_ref: str) -> MailEnvelope:
        # TOP 0 retrieves headers only; RETR (full message) is deliberately absent.
        try:
            response = session.top(number, 0)
        except Exception:
            raise MailOperationError("POP3_TOP_UNAVAILABLE", "read-only TOP unavailable") from None
        if (not isinstance(response, tuple) or len(response) != 3 or not isinstance(response[0], bytes)
            or not response[0].startswith(b"+OK") or not isinstance(response[1], (tuple, list))
            or any(not isinstance(line, bytes) for line in response[1])):
            raise MailOperationError("POP3_TOP_INVALID", "invalid header response")
        lines = response[1]
        if sum(map(len, lines)) > self._MAX_HEADER_BYTES:
            raise MailOperationError("POP3_TOP_TOO_LARGE", "header response too large")
        try:
            raw = b"\r\n".join(lines) + b"\r\n\r\n"
            headers = BytesHeaderParser(policy=default).parsebytes(raw)
            subject = self._decode_header(str(headers.get("Subject", "")))[:512]
            sender = str(headers.get("From", "")).lower()
            date_raw = str(headers.get("Date", ""))
            date = parsedate_to_datetime(date_raw) if date_raw else None
            if date is not None and date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            received_at = max(0, int(date.timestamp())) if date else 0
        except Exception:
            raise MailOperationError("POP3_HEADERS_INVALID", "invalid POP3 headers") from None
        sender_ref = "sender:" + hashlib.sha256(sender.encode("utf-8")).hexdigest()[:24] if sender else None
        return MailEnvelope.from_mapping({
            "provider": self.provider,
            "provider_message_ref": message_ref,
            "received_at": received_at,
            "subject_hint": subject or "(no subject)",
            # Existing MailEnvelope requires nonempty preview. Reuse the
            # actual subject; do not falsely claim full message body read.
            "body_preview": subject or "(no subject)",
            "sender_ref": sender_ref,
        })

    def poll(
        self, account: MailProviderAccount, cursor: MailProviderCursor, *,
        max_messages: int,
    ) -> MailProviderBatch:
        if account.provider != self.provider:
            raise MailOperationError("MAIL_PROVIDER_MISMATCH", "provider mismatch")
        if account.account_ref not in self._accounts or cursor.account_ref != account.account_ref:
            raise MailOperationError("MAIL_CURSOR_ACCOUNT_MISMATCH", "unregistered or mismatched account")
        if not isinstance(max_messages, int) or isinstance(max_messages, bool) or not 1 <= max_messages <= 100:
            raise MailOperationError("MAIL_POLL_LIMIT_INVALID", "invalid poll limit")
        if account.query not in ("all", ""):
            raise MailOperationError("POP3_QUERY_UNSUPPORTED", "POP3 server query unsupported")
        try:
            session = self._factory(account.account_ref)
        except Exception:
            raise MailOperationError("POP3_AUTH_SESSION_UNAVAILABLE", "trusted session unavailable") from None
        try:
            if not callable(getattr(session, "uidl", None)) or not callable(getattr(session, "top", None)):
                raise MailOperationError("POP3_READ_ONLY_SESSION_REQUIRED", "registered TOP/UIDL session required")
            entries = self._uidls(session, account.account_ref)
            if not entries:
                return MailProviderBatch(account.account_ref, self.provider, (), cursor.cursor_ref)
            refs = [ref for _, ref in entries]
            # Cursor is a round-robin checkpoint; POP3 indices are nonmonotonic.
            # Existing MailStateStore handles idempotence using message hashes.
            start = ((refs.index(cursor.cursor_ref) + 1) % len(refs)) if cursor.cursor_ref in refs else 0
            ordered = (entries[start:] + entries[:start])[:max_messages]
            envelopes = tuple(self._message(session, number, ref) for number, ref in ordered)
            return MailProviderBatch(account.account_ref, self.provider, envelopes, ordered[-1][1])
        finally:
            # Factory-owned connection must not leak on success or exception.
            # Close only, never issue DELE or RETR.
            close = getattr(session, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
