"""Offline decoder for captured Philips EP 2200/3200-series UART frames.

This module deliberately has no transport, write, command-building, or device-I/O
surface.  It describes one community-researched protocol revision and must not be
treated as a universal Philips coffee-machine protocol implementation.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
from typing import Final


HEADER: Final = bytes((0xD5, 0x55))
DISPLAY_FRAME_LENGTH: Final = 12
MAINBOARD_FRAME_LENGTH: Final = 19
SUPPORTED_FRAME_LENGTHS: Final = frozenset((DISPLAY_FRAME_LENGTH, MAINBOARD_FRAME_LENGTH))
MAX_CAPTURE_BYTES: Final = 4096

MACHINE_IDENTIFIERS: Final[dict[bytes, tuple[str, ...]]] = {
    bytes.fromhex("00 00 03 02"): ("EP2200", "EP2220/10"),
    bytes.fromhex("01 00 00 02"): ("unknown revision",),
    bytes.fromhex("01 02 00 02"): ("EP2220", "EP2235"),
    bytes.fromhex("01 02 00 03"): ("EP2231",),
    bytes.fromhex("01 03 00 0D"): ("EP2230",),
    bytes.fromhex("01 03 00 0E"): ("EP3243", "EP3246"),
    bytes.fromhex("01 03 00 12"): ("EP3241",),
    bytes.fromhex("01 04 02 04"): ("EP3221",),
}


class ProtocolDecodeError(ValueError):
    """The supplied offline capture is malformed or outside the decoder boundary."""


class Direction(str, Enum):
    DISPLAY_TO_MAINBOARD = "display_to_mainboard"
    MAINBOARD_TO_DISPLAY = "mainboard_to_display"


@dataclass(frozen=True, slots=True)
class DecodedFrame:
    raw: bytes
    direction: Direction
    checksum_valid: bool
    checksum_observed: tuple[int, int]
    checksum_expected: tuple[int, int]
    instruction: int
    machine_identifier: bytes | None
    machine_candidates: tuple[str, ...]
    fields: tuple[tuple[str, int | bool | str], ...]
    unknown_offsets: tuple[int, ...]
    protocol_revision: str = "community_ep_12_19_byte_v1"

    def field(self, name: str) -> int | bool | str | None:
        """Return a decoded field without implying that it is authoritative telemetry."""

        return dict(self.fields).get(name)


def projected_crc16_ccitt(data: bytes | bytearray | memoryview) -> tuple[int, int]:
    """Return the two observed 6-bit checksum symbols for frame bytes before CRC.

    Community captures fit CRC-16/CCITT (poly 0x1021, init 0xAAAA,
    non-reflected), with only bits 2..7 of each result byte transmitted.  Because
    four CRC bits are discarded, this validates the observed projection rather
    than proving a unique full-width CRC initialization.
    """

    crc = 0xAAAA
    for octet in bytes(data):
        crc ^= octet << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return ((crc & 0xFF) >> 2, (crc >> 8) >> 2)


# A compatibility-friendly name for callers interested only in checksum validation.
calculate_checksum = projected_crc16_ccitt


def parse_hex_capture(text: str, *, max_bytes: int = MAX_CAPTURE_BYTES) -> bytes:
    """Parse a whitespace/separator-delimited hex capture with a hard size bound."""

    if not isinstance(text, str):
        raise TypeError("capture must be text")
    if max_bytes < 1 or max_bytes > MAX_CAPTURE_BYTES:
        raise ValueError(f"max_bytes must be between 1 and {MAX_CAPTURE_BYTES}")
    stripped = text.strip()
    if not stripped:
        raise ProtocolDecodeError("empty capture")
    tokens = [token for token in re.split(r"[\s,:;|\-]+", stripped) if token]
    if len(tokens) > max_bytes:
        raise ProtocolDecodeError("capture exceeds offline decoder byte limit")
    if any(re.fullmatch(r"(?:0[xX])?[0-9a-fA-F]{2}", token) is None for token in tokens):
        raise ProtocolDecodeError("capture must contain complete hexadecimal byte tokens")
    return bytes(int(token[2:] if token.lower().startswith("0x") else token, 16) for token in tokens)


def decode_frame(frame: bytes | bytearray | memoryview | str, *, require_checksum: bool = True) -> DecodedFrame:
    """Decode one already-captured frame without producing or transmitting bytes."""

    raw = parse_hex_capture(frame) if isinstance(frame, str) else bytes(frame)
    if len(raw) not in SUPPORTED_FRAME_LENGTHS:
        raise ProtocolDecodeError("unsupported frame length; expected exactly 12 or 19 bytes")
    if not raw.startswith(HEADER):
        raise ProtocolDecodeError("invalid frame header")
    # Published captures use six-bit symbols after the two-byte header.
    if any(octet > 0x3F for octet in raw[2:]):
        raise ProtocolDecodeError("payload/checksum contains a non-six-bit symbol")

    expected = projected_crc16_ccitt(raw[:-2])
    observed = (raw[-2], raw[-1])
    valid = observed == expected
    if require_checksum and not valid:
        raise ProtocolDecodeError("checksum mismatch")

    if len(raw) == DISPLAY_FRAME_LENGTH:
        return _decode_display_frame(raw, valid, observed, expected)
    return _decode_mainboard_frame(raw, valid, observed, expected)


# Short alias retained for straightforward use by offline audit scripts.
decode = decode_frame


def _decode_display_frame(
    raw: bytes,
    valid: bool,
    observed: tuple[int, int],
    expected: tuple[int, int],
) -> DecodedFrame:
    machine_id = raw[3:7]
    fields: tuple[tuple[str, int | bool | str], ...] = (
        ("drink_button_bits", raw[7]),
        ("settings_button_bits", raw[8]),
        ("play_pause_pressed", raw[9] == 0x01),
    )
    return DecodedFrame(
        raw=raw,
        direction=Direction.DISPLAY_TO_MAINBOARD,
        checksum_valid=valid,
        checksum_observed=observed,
        checksum_expected=expected,
        instruction=raw[2],
        machine_identifier=machine_id,
        machine_candidates=MACHINE_IDENTIFIERS.get(machine_id, ()),
        fields=fields,
        unknown_offsets=(),
    )


def _decode_mainboard_frame(
    raw: bytes,
    valid: bool,
    observed: tuple[int, int],
    expected: tuple[int, int],
) -> DecodedFrame:
    # Names describe observed display indications, not physical sensor truth.
    fields: tuple[tuple[str, int | bool | str], ...] = (
        ("espresso_led_code", raw[3]),
        ("hot_water_led_code", raw[4]),
        ("coffee_led_code", raw[5]),
        ("cappuccino_or_steam_led_code", raw[6]),
        ("bean_level_code", raw[8]),
        ("bean_group_code", raw[9]),
        ("volume_level_code", raw[10]),
        ("volume_or_aquaclean_code", raw[11]),
        ("water_empty_indicated", raw[14] == 0x38),
        ("waste_indicated", raw[15] == 0x07),
        ("warning_indicated", raw[15] == 0x38),
        ("play_pause_led_on", raw[16] == 0x07),
    )
    return DecodedFrame(
        raw=raw,
        direction=Direction.MAINBOARD_TO_DISPLAY,
        checksum_valid=valid,
        checksum_observed=observed,
        checksum_expected=expected,
        instruction=raw[2],
        machine_identifier=None,
        machine_candidates=(),
        fields=fields,
        unknown_offsets=(7, 12, 13),
    )


__all__ = [
    "DecodedFrame",
    "Direction",
    "DISPLAY_FRAME_LENGTH",
    "HEADER",
    "MACHINE_IDENTIFIERS",
    "MAINBOARD_FRAME_LENGTH",
    "MAX_CAPTURE_BYTES",
    "ProtocolDecodeError",
    "SUPPORTED_FRAME_LENGTHS",
    "calculate_checksum",
    "decode",
    "decode_frame",
    "parse_hex_capture",
    "projected_crc16_ccitt",
]
