"""Offline decoder for two historical Philips 5400 protocol references.

This module intentionally has no I/O and no encoding/transmission API.  Its
inputs are previously captured bytes and caller supplied timestamps.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Hashable


HEADER = b"\xaa\xaa\xaa"
TRAILER = 0x55


class ReferenceVariant(str, Enum):
    OLD_5400_0A = "OLD_5400_0A"
    MARKOBEL_5400_0C = "MARKOBEL_5400_0C"
    EP5547_90_UNKNOWN = "EP5547_90_UNKNOWN"


class CRCByteOrder(str, Enum):
    LITTLE = "little"
    BIG = "big"


@dataclass(frozen=True)
class Diagnostic:
    direction: Hashable
    code: str
    detail: str
    dropped: bytes = b""


@dataclass(frozen=True)
class DecodedFrame:
    variant: ReferenceVariant
    revision: str | None
    capture_direction: Hashable
    timestamp: float | None
    raw: bytes
    command: int
    counter: int
    declared_length: int
    body: bytes
    crc: int
    crc_byte_order: CRCByteOrder
    semantic: dict[str, Any]
    duplicate: bool = False
    stale: bool | None = None


@dataclass
class FeedResult:
    frames: list[DecodedFrame] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)

    def extend(self, other: "FeedResult") -> None:
        self.frames.extend(other.frames)
        self.diagnostics.extend(other.diagnostics)


@dataclass
class _Stream:
    buffer: bytearray = field(default_factory=bytearray)


class Philips5400Decoder:
    """Bounded, stateful decoder for offline byte captures.

    Streams are independent by ``direction``.  CRC byte order is strict and
    configured once; the decoder never tries both orders.  ``now`` and all
    timestamps are supplied by the caller, so decoding never reads a clock.
    """

    def __init__(
        self,
        variant: ReferenceVariant | str,
        *,
        crc_byte_order: CRCByteOrder | str = CRCByteOrder.LITTLE,
        revision: str | None = None,
        max_buffer: int = 4096,
        duplicate_window: float | None = None,
        freshness_ttl: float | None = None,
    ) -> None:
        self.variant = ReferenceVariant(variant)
        self.crc_byte_order = CRCByteOrder(crc_byte_order)
        if max_buffer < 266:
            raise ValueError("max_buffer must hold the largest one-byte-length frame")
        if duplicate_window is not None and duplicate_window < 0:
            raise ValueError("duplicate_window must be non-negative")
        if freshness_ttl is not None and freshness_ttl < 0:
            raise ValueError("freshness_ttl must be non-negative")
        self.revision = revision
        self.max_buffer = max_buffer
        self.duplicate_window = duplicate_window
        self.freshness_ttl = freshness_ttl
        self._streams: dict[Hashable, _Stream] = {}
        self._seen: dict[tuple[Hashable, bytes], float] = {}

    def feed(
        self,
        data: bytes | bytearray | memoryview,
        *,
        direction: Hashable,
        timestamp: float | None = None,
        now: float | None = None,
    ) -> FeedResult:
        stream = self._streams.setdefault(direction, _Stream())
        stream.buffer.extend(bytes(data))
        result = FeedResult()
        if len(stream.buffer) > self.max_buffer:
            excess = len(stream.buffer) - self.max_buffer
            dropped = bytes(stream.buffer[:excess])
            del stream.buffer[:excess]
            result.diagnostics.append(Diagnostic(direction, "buffer_limit", "oldest bytes discarded", dropped))
        self._drain(stream, result, direction, timestamp, now)
        return result

    def finalize(
        self,
        *,
        direction: Hashable | None = None,
        timestamp: float | None = None,
        now: float | None = None,
    ) -> FeedResult:
        result = FeedResult()
        directions = [direction] if direction is not None else list(self._streams)
        for key in directions:
            stream = self._streams.setdefault(key, _Stream())
            self._drain(stream, result, key, timestamp, now)
            if stream.buffer:
                raw = bytes(stream.buffer)
                code = "unsupported_d5_crc16" if raw.startswith(b"\xd5") and raw.endswith(b"\x55") else "truncated"
                result.diagnostics.append(Diagnostic(key, code, "bytes remaining at end of capture", raw))
                stream.buffer.clear()
        return result

    def _drain(self, stream: _Stream, out: FeedResult, direction: Hashable, timestamp: float | None, now: float | None) -> None:
        buf = stream.buffer
        while True:
            if len(buf) >= 2 and buf[0] == 0xD5 and buf[-1] == TRAILER:
                raw = bytes(buf)
                buf.clear()
                out.diagnostics.append(Diagnostic(direction, "unsupported_d5_crc16", "D5/55 CRC16 framing is not supported", raw))
                return
            start = buf.find(HEADER)
            if start < 0:
                keep = min(2, len(buf))
                if len(buf) > keep:
                    dropped = bytes(buf[:-keep]) if keep else bytes(buf)
                    if keep:
                        del buf[:-keep]
                    else:
                        buf.clear()
                    out.diagnostics.append(Diagnostic(direction, "noise", "non-header bytes discarded", dropped))
                return
            if start:
                dropped = bytes(buf[:start])
                del buf[:start]
                out.diagnostics.append(Diagnostic(direction, "noise", "bytes before header discarded", dropped))
            if len(buf) < 6:
                return
            total = buf[5] + 11
            if len(buf) < total:
                # An incomplete corrupt candidate must not hide a later complete,
                # valid frame.  Only resync early when that later frame validates.
                later = self._find_complete_valid_header(buf, 1)
                if later is None:
                    return
                dropped = bytes(buf[:later])
                del buf[:later]
                out.diagnostics.append(Diagnostic(direction, "incomplete_resync", "incomplete candidate skipped for later valid frame", dropped))
                continue
            raw = bytes(buf[:total])
            if raw[-1] != TRAILER:
                out.diagnostics.append(Diagnostic(direction, "bad_trailer", "declared frame does not end in 55", raw))
                del buf[0]
                continue
            expected = zlib.crc32(raw[3 : 6 + raw[5]]) & 0xFFFFFFFF
            actual = int.from_bytes(raw[-5:-1], self.crc_byte_order.value)
            if actual != expected:
                out.diagnostics.append(Diagnostic(direction, "bad_crc", "CRC does not match configured byte order", raw))
                del buf[0]
                continue
            del buf[:total]
            out.frames.append(self._decode(raw, direction, timestamp, now, expected))

    def _find_complete_valid_header(self, buf: bytearray, offset: int) -> int | None:
        pos = buf.find(HEADER, offset)
        while pos >= 0:
            if len(buf) >= pos + 6:
                total = buf[pos + 5] + 11
                if len(buf) >= pos + total:
                    raw = bytes(buf[pos : pos + total])
                    expected = zlib.crc32(raw[3 : 6 + raw[5]]) & 0xFFFFFFFF
                    if raw[-1] == TRAILER and int.from_bytes(raw[-5:-1], self.crc_byte_order.value) == expected:
                        return pos
            pos = buf.find(HEADER, pos + 1)
        return None

    def _decode(self, raw: bytes, direction: Hashable, timestamp: float | None, now: float | None, crc: int) -> DecodedFrame:
        command, counter, length = raw[3], raw[4], raw[5]
        body = raw[6 : 6 + length]
        semantic = self._semantic(command, body)
        duplicate = False
        if self.duplicate_window is not None and timestamp is not None:
            key = (direction, raw)
            previous = self._seen.get(key)
            duplicate = previous is not None and 0 <= timestamp - previous <= self.duplicate_window
            self._seen[key] = timestamp
        stale = None
        if self.freshness_ttl is not None and timestamp is not None and now is not None:
            stale = now - timestamp > self.freshness_ttl
        return DecodedFrame(self.variant, self.revision, direction, timestamp, raw, command, counter, length, body, crc, self.crc_byte_order, semantic, duplicate, stale)

    def _semantic(self, command: int, body: bytes) -> dict[str, Any]:
        base: dict[str, Any] = {"kind": "unknown_command", "raw_body": body}
        if self.variant is ReferenceVariant.EP5547_90_UNKNOWN:
            return {**base, "capabilities_verified": False}
        if command == 0x90:
            required = 10 if self.variant is ReferenceVariant.OLD_5400_0A else 12
            if len(body) != required:
                return {"kind": "recipe_width_mismatch", "expected_length": required, "raw_body": body}
            return self._old_recipe(body) if required == 10 else self._new_recipe(body)
        if self.variant is ReferenceVariant.MARKOBEL_5400_0C and command == 0xB0:
            if len(body) < 4:
                return {"kind": "mainboard_truncated", "raw_body": body}
            flags = body[3]
            return {"kind": "mainboard_candidate", "state_raw": body[0], "warning_flags_raw": flags,
                    "water_issue": bool(flags & 0x40), "tray_or_bin_open": bool(flags & 0x80),
                    "unknown_warning_bits": flags & 0x3F, "raw_body": body}
        if self.variant is ReferenceVariant.MARKOBEL_5400_0C and command == 0xBB:
            if len(body) < 30:
                return {"kind": "warning_truncated", "raw_body": body}
            code = body[29]
            names = {0x03: "grounds_bin_full", 0x05: "water", 0x14: "beans_empty"}
            return {"kind": "warning_candidate", "warning_code_raw": code, "warning_candidate": names.get(code), "raw_body": body}
        if self.variant is ReferenceVariant.MARKOBEL_5400_0C and command == 0xB5:
            return {"kind": "b5_unknown", "raw_body": body}
        if command in (0xFF, 0xFE):
            return {"kind": "keepalive_or_ack_observation", "channel": command, "raw_body": body}
        return base

    @staticmethod
    def _old_recipe(body: bytes) -> dict[str, Any]:
        type_tuple = (body[0], body[3], body[4])
        return {"kind": "recipe_old", "type_tuple_raw": type_tuple, "drink_candidates": [],
                "strength_code_raw": body[1], "portions_flags_raw": body[2], "milk_mode_raw": body[5],
                "first_nominal_volume": int.from_bytes(body[6:8], "little"),
                "second_nominal_volume": int.from_bytes(body[8:10], "little"),
                "second_volume_semantics": "extra_water_for_americano_otherwise_ambiguous",
                "raw_body": body}

    @staticmethod
    def _new_recipe(body: bytes) -> dict[str, Any]:
        flags = body[2]
        return {"kind": "recipe_new", "type_raw": body[0], "bean_code_raw": body[1],
                "extra_shot_flags_raw": flags, "extra_shot_known": flags in (0, 1),
                "unknown_constants_raw": body[3:5], "foam_indication_raw": body[5],
                "first_nominal_volume": int.from_bytes(body[6:8], "little"),
                "second_nominal_volume": int.from_bytes(body[8:10], "little"),
                "unknown_tail_raw": body[10:12], "raw_body": body}


def crc32_ieee(data: bytes) -> int:
    """Return standard reflected IEEE CRC-32 as an unsigned integer."""
    return zlib.crc32(data) & 0xFFFFFFFF
