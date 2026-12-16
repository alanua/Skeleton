"""Bounded, side-effect-free decoder for EXO Coffee sniffer NDJSON.

The letters A and B are firmware logical channels.  They do not establish the
physical direction or the meaning of captured bytes.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from types import MappingProxyType
from typing import Iterable, Iterator, Mapping

MAX_LINE_BYTES = 4096
MAX_CAPTURE_BYTES = 128
MAX_JSON_DEPTH = 12
MAX_UINT32 = (1 << 32) - 1
MAX_UINT64 = (1 << 64) - 1
_V1_DEVICE = "EXO_COFFEE_BENCH_V1"
_V2_DEVICE = "EXO_COFFEE_SNIFFER_V2"


class CaptureDecodeError(ValueError):
    """A safe, record-local decoding error (input is never included)."""


@dataclass(frozen=True)
class CaptureRecord:
    """A validated wire record with its decoded wire object preserved."""

    type: str
    raw: Mapping[str, object]
    source_channel: str | None = None
    session: str | None = None
    sequence_event: str | None = None
    sequence_gap: int = 0


@dataclass(frozen=True)
class DecodeResult:
    """One recoverable result from :func:`iter_records`."""

    record: CaptureRecord | None = None
    error: CaptureDecodeError | None = None


def _reject_constant(_: str) -> object:
    raise CaptureDecodeError("non-finite JSON number")


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise CaptureDecodeError("duplicate JSON object key")
        result[key] = value
    return result


def _check_depth(value: object, depth: int = 1) -> None:
    if depth > MAX_JSON_DEPTH:
        raise CaptureDecodeError("JSON nesting limit exceeded")
    if isinstance(value, dict):
        for item in value.values():
            _check_depth(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_depth(item, depth + 1)
    elif isinstance(value, float) and not math.isfinite(value):
        raise CaptureDecodeError("non-finite JSON number")


def _integer(value: Mapping[str, object], name: str, maximum: int, *, minimum: int = 0) -> int:
    item = value.get(name)
    if isinstance(item, bool) or not isinstance(item, int) or not minimum <= item <= maximum:
        raise CaptureDecodeError(f"invalid {name}")
    return item


def _boolean(value: Mapping[str, object], name: str) -> bool:
    item = value.get(name)
    if not isinstance(item, bool):
        raise CaptureDecodeError(f"invalid {name}")
    return item


def _text(value: Mapping[str, object], name: str, *, maximum: int = 128) -> str:
    item = value.get(name)
    if not isinstance(item, str) or not item or len(item.encode("utf-8")) > maximum:
        raise CaptureDecodeError(f"invalid {name}")
    return item


def decode_record(line: bytes | str) -> Mapping[str, object]:
    """Decode and validate one firmware record without sequence state."""
    if isinstance(line, bytes):
        if not line or len(line) > MAX_LINE_BYTES:
            raise CaptureDecodeError("invalid record size")
        try:
            text = line.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CaptureDecodeError("invalid record encoding") from exc
    elif isinstance(line, str):
        if not line or len(line.encode("utf-8")) > MAX_LINE_BYTES:
            raise CaptureDecodeError("invalid record size")
        text = line
    else:
        raise CaptureDecodeError("record must be bytes or text")
    try:
        value = json.loads(text, object_pairs_hook=_object, parse_constant=_reject_constant)
    except CaptureDecodeError:
        raise
    except (json.JSONDecodeError, RecursionError) as exc:
        raise CaptureDecodeError("invalid JSON record") from exc
    if not isinstance(value, dict):
        raise CaptureDecodeError("record must be an object")
    _check_depth(value)
    kind = _text(value, "type", maximum=16)
    if kind not in {"HELLO", "HEARTBEAT", "CAPTURE", "LOSS"}:
        raise CaptureDecodeError("invalid record type")

    if value.get("device") == _V1_DEVICE:
        if kind != "HEARTBEAT":
            raise CaptureDecodeError("invalid bench record type")
        _boolean(value, "capture_enabled")
        _integer(value, "uptime_ms", MAX_UINT64)
        return MappingProxyType(value)

    if kind in {"HELLO", "HEARTBEAT"}:
        if value.get("device") != _V2_DEVICE or _integer(value, "protocol", MAX_UINT32) != 2:
            raise CaptureDecodeError("invalid v2 identity")
        _boolean(value, "capture_enabled")
        _boolean(value, "synthetic")
        _text(value, "firmware_build", maximum=128)
        _integer(value, "baud", MAX_UINT32, minimum=1)
        channels = value.get("channels")
        if not isinstance(channels, dict) or set(channels) != {"A", "B"}:
            raise CaptureDecodeError("invalid channels")
        for channel in ("A", "B"):
            status = channels[channel]
            if not isinstance(status, dict):
                raise CaptureDecodeError("invalid channel status")
            _integer(status, "next_seq", MAX_UINT64)
            _integer(status, "lost_events", MAX_UINT32)
            _integer(status, "events", MAX_UINT64)
    else:
        if value.get("channel") not in {"A", "B"}:
            raise CaptureDecodeError("invalid channel")
        _integer(value, "seq", MAX_UINT64)
        _integer(value, "t_us", MAX_UINT64)
        _integer(value, "lost_events", MAX_UINT32)
        _boolean(value, "synthetic")
        if kind == "CAPTURE":
            length = _integer(value, "len", MAX_CAPTURE_BYTES, minimum=1)
            payload = value.get("hex")
            if (
                not isinstance(payload, str)
                or len(payload) != length * 2
                or any(character not in "0123456789abcdefABCDEF" for character in payload)
            ):
                raise CaptureDecodeError("invalid capture hex")
            try:
                bytes.fromhex(payload)
            except ValueError as exc:
                raise CaptureDecodeError("invalid capture hex") from exc
        else:
            _text(value, "reason", maximum=128)

    session = value.get("session")
    if session is not None and (not isinstance(session, str) or not 1 <= len(session) <= 64):
        raise CaptureDecodeError("invalid session")
    transport = value.get("transport")
    if transport is not None and (not isinstance(transport, str) or not 1 <= len(transport) <= 16):
        raise CaptureDecodeError("invalid transport")
    if "transport_generation" in value:
        _integer(value, "transport_generation", MAX_UINT32)
    return MappingProxyType(value)


class CaptureReceiver:
    """Stateful validator for session, synthetic mode, and per-channel sequence."""

    def __init__(self) -> None:
        self._session: str | None = None
        self._mode: bool | None = None
        self._next: dict[str, int] = {}
        self._last_time: dict[str, int] = {}

    def accept(self, line: bytes | str) -> CaptureRecord:
        raw = decode_record(line)
        kind = str(raw["type"])
        session_value = raw.get("session")
        session = session_value if isinstance(session_value, str) else None
        sequence_event: str | None = None
        gap = 0

        if session is not None and session != self._session:
            sequence_event = "new_session" if self._session is not None else "session_started"
            self._session = session
            self._mode = None
            self._next.clear()
            self._last_time.clear()

        if "synthetic" in raw:
            synthetic = bool(raw["synthetic"])
            if self._mode is not None and synthetic != self._mode:
                raise CaptureDecodeError("synthetic and real records cannot share a session")
            self._mode = synthetic

        channel_value = raw.get("channel")
        channel = channel_value if isinstance(channel_value, str) else None
        if channel is not None:
            seq = int(raw["seq"])
            timestamp = int(raw["t_us"])
            if timestamp < self._last_time.get(channel, 0):
                raise CaptureDecodeError("t_us regressed within session")
            self._last_time[channel] = timestamp
            expected = self._next.get(channel)
            if expected is not None:
                if seq < expected:
                    sequence_event = "regression"
                elif seq > expected:
                    sequence_event = "gap"
                    gap = seq - expected
            self._next[channel] = seq + 1
        return CaptureRecord(kind, raw, channel, session, sequence_event, gap)


def iter_records(lines: Iterable[bytes | str], *, limit: int = 1000) -> Iterator[DecodeResult]:
    """Yield at most *limit* results; malformed records remain recoverable."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    receiver = CaptureReceiver()
    for index, line in enumerate(lines):
        if index >= limit:
            break
        try:
            yield DecodeResult(record=receiver.accept(line))
        except CaptureDecodeError as exc:
            yield DecodeResult(error=exc)


# Compatibility name for callers that use validation terminology.
validate_record = decode_record
