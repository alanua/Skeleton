"""Side-effect-free decoder for EXO coffee sniffer NDJSON streams.

The module deliberately knows nothing about serial devices or appliances.  Callers
must select and open a readable binary stream themselves and pass it to
``iter_exo_coffee_stream``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from typing import Any, BinaryIO, Iterator, Mapping


MAX_LINE_BYTES = 4096
MAX_CHUNK_BYTES = 65536
MAX_CAPTURE_BYTES = 128
_HEX = re.compile(r"^[0-9A-Fa-f]*$")
_DIRECTIONS = frozenset({"RX", "TX"})
_CHANNELS = frozenset({"A", "B"})
_RECORD_TYPES = frozenset({"HELLO", "HEARTBEAT", "CAPTURE", "LOSS"})
_PROTOCOLS = frozenset({"EXO_COFFEE_SNIFFER_V2", "EXO_COFFEE_BENCH_V1"})
_SEQ_MODULUS = 1 << 32


@dataclass(frozen=True)
class DecodeError:
    """A recoverable error for exactly one input line or chunk."""

    code: str
    message: str
    raw_line: bytes = b""


@dataclass(frozen=True)
class DecodedRecord:
    """A validated record, including its original representation and annotations."""

    type: str
    fields: Mapping[str, Any]
    raw_line: bytes
    raw_bytes: bytes | None = None
    anomalies: tuple[str, ...] = ()
    sequence_gap: int = 0
    lost_events_delta: int = 0
    synthetic: bool = False


DecodeEvent = DecodedRecord | DecodeError


class _InvalidRecord(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class NDJSONDecoder:
    """Incrementally decode a bounded EXO coffee NDJSON byte stream.

    ``feed`` accepts bytes-like chunks and returns at most ``max_events_per_feed``
    events.  Chunk size is bounded so that this limit is enforceable without an
    unbounded internal output queue.  An overlong line is discarded through its
    newline, after which decoding resumes safely.
    """

    max_line_bytes: int = MAX_LINE_BYTES
    max_chunk_bytes: int = MAX_CHUNK_BYTES
    max_events_per_feed: int = 32769
    _line: bytearray = field(default_factory=bytearray, init=False, repr=False)
    _discarding: bool = field(default=False, init=False, repr=False)
    _sequence: dict[str, int] = field(default_factory=dict, init=False, repr=False)
    _timestamps: dict[str, int] = field(default_factory=dict, init=False, repr=False)
    _lost_events: dict[str, int] = field(default_factory=dict, init=False, repr=False)
    _synthetic: bool | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if not _is_int(self.max_line_bytes) or self.max_line_bytes < 1:
            raise ValueError("max_line_bytes must be a positive integer")
        if not _is_int(self.max_chunk_bytes) or self.max_chunk_bytes < 1:
            raise ValueError("max_chunk_bytes must be a positive integer")
        if not _is_int(self.max_events_per_feed) or self.max_events_per_feed < 1:
            raise ValueError("max_events_per_feed must be a positive integer")

    def feed(self, chunk: bytes | bytearray | memoryview) -> list[DecodeEvent]:
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            raise TypeError("chunk must be bytes-like")
        data = bytes(chunk)
        if len(data) > self.max_chunk_bytes:
            return [DecodeError("chunk_too_large", f"chunk exceeds {self.max_chunk_bytes} bytes")]

        events: list[DecodeEvent] = []
        for index, byte in enumerate(data):
            if self._discarding:
                if byte == 10:
                    self._discarding = False
                continue
            if byte == 10:
                raw = bytes(self._line)
                self._line.clear()
                if raw.endswith(b"\r"):
                    raw = raw[:-1]
                events.append(self._decode_line(raw))
            elif len(self._line) >= self.max_line_bytes:
                raw_prefix = bytes(self._line)
                self._line.clear()
                self._discarding = True
                events.append(
                    DecodeError(
                        "line_too_large",
                        f"line exceeds {self.max_line_bytes} bytes; discarded through newline",
                        raw_prefix,
                    )
                )
            else:
                self._line.append(byte)
            if len(events) >= self.max_events_per_feed:
                # This is reachable only with a caller-selected event bound.  Drop
                # the rest of this already-bounded chunk rather than queueing it.
                events[-1] = DecodeError(
                    "output_limit",
                    "feed output limit reached; final event and chunk remainder discarded",
                )
                self._line.clear()
                self._discarding = not data[index + 1 :].endswith(b"\n")
                break
        return events

    def finish(self) -> list[DecodeEvent]:
        """Finish input and report an unterminated or oversized final line."""

        if self._discarding:
            self._discarding = False
            return [DecodeError("truncated_oversize_line", "stream ended while discarding oversized line")]
        if not self._line:
            return []
        raw = bytes(self._line)
        self._line.clear()
        return [DecodeError("unterminated_line", "stream ended before newline", raw)]

    def _decode_line(self, raw: bytes) -> DecodeEvent:
        if not raw:
            return DecodeError("empty_line", "empty NDJSON line", raw)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return DecodeError("invalid_utf8", "line is not valid UTF-8", raw)
        try:
            value = json.loads(text)
        except json.JSONDecodeError as exc:
            return DecodeError("malformed_json", f"invalid JSON: {exc.msg}", raw)
        if not isinstance(value, dict):
            return DecodeError("invalid_record", "record must be a JSON object", raw)
        try:
            return self._validate(value, raw)
        except _InvalidRecord as exc:
            return DecodeError(exc.code, str(exc), raw)

    def _validate(self, value: dict[str, Any], raw: bytes) -> DecodedRecord:
        record_type = _required_string(value, "type")
        if record_type not in _RECORD_TYPES:
            raise _InvalidRecord("unknown_type", f"unsupported record type: {record_type}")

        synthetic = value.get("synthetic", False)
        if not isinstance(synthetic, bool):
            raise _InvalidRecord("invalid_synthetic", "synthetic must be a boolean")
        if self._synthetic is not None and synthetic != self._synthetic:
            raise _InvalidRecord("mixed_provenance", "refusing to mix synthetic and real records")

        raw_bytes: bytes | None = None
        anomalies: list[str] = []
        sequence_gap = 0
        lost_delta = 0

        if record_type in {"HELLO", "HEARTBEAT"}:
            protocol = _required_string(value, "protocol")
            if protocol not in _PROTOCOLS:
                raise _InvalidRecord("invalid_protocol", f"unsupported protocol: {protocol}")
            if protocol == "EXO_COFFEE_SNIFFER_V2":
                version = _required_int(value, "version", minimum=2)
                if version != 2:
                    raise _InvalidRecord("invalid_version", "sniffer protocol version must be 2")
            elif "version" in value:
                _required_int(value, "version", minimum=1)
            for boolean_field in ("capture_enabled", "verified"):
                if boolean_field in value and not isinstance(value[boolean_field], bool):
                    raise _InvalidRecord(
                        f"invalid_{boolean_field}", f"{boolean_field} must be a boolean"
                    )

        else:
            channel = _required_string(value, "channel")
            if channel not in _CHANNELS:
                raise _InvalidRecord("invalid_channel", "channel must be A or B")
            seq = _required_int(value, "seq", minimum=0)
            t_us = _required_int(value, "t_us", minimum=0)
            lost_events = _required_int(value, "lost_events", minimum=0)

            previous_seq = self._sequence.get(channel)
            if previous_seq is not None:
                if previous_seq == _SEQ_MODULUS - 1 and seq == 0:
                    anomalies.append("sequence_wrap")
                elif seq <= previous_seq:
                    anomalies.append("sequence_reset")
                elif seq > previous_seq + 1:
                    sequence_gap = seq - previous_seq - 1
                    anomalies.append("sequence_gap")
            previous_time = self._timestamps.get(channel)
            if previous_time is not None:
                if t_us < previous_time:
                    anomalies.append("timestamp_regression")
                elif t_us == previous_time:
                    anomalies.append("timestamp_not_increasing")
            previous_lost = self._lost_events.get(channel)
            if previous_lost is not None:
                if lost_events < previous_lost:
                    anomalies.append("lost_events_reset")
                else:
                    lost_delta = lost_events - previous_lost
                    if lost_delta:
                        anomalies.append("data_discontinuity")

            if record_type == "CAPTURE":
                length = _required_int(value, "len", minimum=1)
                if length > MAX_CAPTURE_BYTES:
                    raise _InvalidRecord("invalid_length", f"len must be at most {MAX_CAPTURE_BYTES}")
                hex_data = _required_string(value, "data")
                if len(hex_data) != length * 2:
                    raise _InvalidRecord("hex_length_mismatch", "data must contain exactly len bytes")
                if not _HEX.fullmatch(hex_data):
                    raise _InvalidRecord("invalid_hex", "data must contain ASCII hexadecimal characters only")
                direction = _required_string(value, "direction")
                if direction not in _DIRECTIONS:
                    raise _InvalidRecord("invalid_direction", "direction must be RX or TX")
                raw_bytes = bytes.fromhex(hex_data)
            else:
                reason = _required_string(value, "reason")
                if not reason:
                    raise _InvalidRecord("invalid_reason", "reason must not be empty")
                if lost_delta == 0:
                    # A LOSS record is itself a discontinuity even when it is the
                    # first observation or a firmware counter was reset.
                    anomalies.append("data_discontinuity")

            self._sequence[channel] = seq
            self._timestamps[channel] = t_us
            self._lost_events[channel] = lost_events

        self._synthetic = synthetic
        return DecodedRecord(
            type=record_type,
            fields=dict(value),
            raw_line=raw,
            raw_bytes=raw_bytes,
            anomalies=tuple(dict.fromkeys(anomalies)),
            sequence_gap=sequence_gap,
            lost_events_delta=lost_delta,
            synthetic=synthetic,
        )


def iter_exo_coffee_stream(
    stream: BinaryIO,
    *,
    chunk_size: int = 4096,
    decoder: NDJSONDecoder | None = None,
) -> Iterator[DecodeEvent]:
    """Yield decoded events from a caller-selected readable binary stream.

    The function performs only explicit reads on ``stream``.  It never discovers a
    device, writes to the stream, or stores output.  ``chunk_size`` is bounded by the
    decoder's configured maximum.
    """

    active = decoder if decoder is not None else NDJSONDecoder()
    if not _is_int(chunk_size) or not 1 <= chunk_size <= active.max_chunk_bytes:
        raise ValueError(f"chunk_size must be between 1 and {active.max_chunk_bytes}")
    while True:
        chunk = stream.read(chunk_size)
        if chunk == b"":
            break
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            raise TypeError("stream.read() must return bytes-like data")
        yield from active.feed(chunk)
    yield from active.finish()


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _required_int(value: Mapping[str, Any], key: str, *, minimum: int) -> int:
    item = value.get(key)
    if not _is_int(item):
        raise _InvalidRecord(f"invalid_{key}", f"{key} must be an integer (not boolean)")
    if item < minimum:
        raise _InvalidRecord(f"invalid_{key}", f"{key} must be at least {minimum}")
    return item


def _required_string(value: Mapping[str, Any], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str):
        raise _InvalidRecord(f"invalid_{key}", f"{key} must be a string")
    return item
