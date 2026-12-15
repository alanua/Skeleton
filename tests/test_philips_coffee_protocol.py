from __future__ import annotations

import pytest

from integrations.philips_coffee_protocol import (
    Direction,
    MAX_CAPTURE_BYTES,
    ProtocolDecodeError,
    decode_frame,
    parse_hex_capture,
    projected_crc16_ccitt,
)


def test_published_checksum_check_vector() -> None:
    body = bytes.fromhex("D5 55 00 00 00 00 00 00 00 00")
    assert projected_crc16_ccitt(body) == (0x03, 0x01)


def test_decodes_captured_ep2231_status_request_without_command_surface() -> None:
    result = decode_frame("D5 55 00 01 02 00 03 00 00 00 3C 2B")

    assert result.direction is Direction.DISPLAY_TO_MAINBOARD
    assert result.checksum_valid
    assert result.machine_candidates == ("EP2231",)
    assert result.field("drink_button_bits") == 0
    assert result.field("play_pause_pressed") is False


def test_decodes_captured_idle_led_response_as_indications() -> None:
    result = decode_frame(bytes.fromhex("D5 55 00 07 07 07 07 00 00 00 00 00 00 00 00 00 00 07 2B"))

    assert result.direction is Direction.MAINBOARD_TO_DISPLAY
    assert result.field("espresso_led_code") == 7
    assert result.field("water_empty_indicated") is False
    assert result.unknown_offsets == (7, 12, 13)


def test_unknown_machine_identifier_is_preserved_without_guessing() -> None:
    body = bytes.fromhex("D5 55 00 02 03 04 05 00 00 00")
    frame = body + bytes(projected_crc16_ccitt(body))
    result = decode_frame(frame)

    assert result.machine_identifier == bytes.fromhex("02 03 04 05")
    assert result.machine_candidates == ()


def test_bad_checksum_fails_closed_but_can_be_inspected_explicitly() -> None:
    frame = "D5 55 00 00 00 00 00 00 00 00 00 00"
    with pytest.raises(ProtocolDecodeError, match="checksum"):
        decode_frame(frame)

    assert decode_frame(frame, require_checksum=False).checksum_valid is False


@pytest.mark.parametrize(
    "frame, message",
    [
        ("D5 55", "length"),
        ("AA 55 00 00 00 00 00 00 00 00 00 00", "header"),
        ("D5 55 40 00 00 00 00 00 00 00 00 00", "six-bit"),
    ],
)
def test_malformed_frames_are_rejected(frame: str, message: str) -> None:
    with pytest.raises(ProtocolDecodeError, match=message):
        decode_frame(frame, require_checksum=False)


def test_hex_parser_is_token_strict_and_bounded() -> None:
    assert parse_hex_capture("0xD5, 55:00") == bytes.fromhex("D5 55 00")
    with pytest.raises(ProtocolDecodeError, match="complete hexadecimal"):
        parse_hex_capture("D5 5")
    with pytest.raises(ProtocolDecodeError, match="limit"):
        parse_hex_capture("00 " * (MAX_CAPTURE_BYTES + 1))


def test_module_exposes_no_transport_or_command_builder() -> None:
    import integrations.philips_coffee_protocol as protocol

    forbidden = ("serial", "socket", "send", "write", "build_command", "encode_frame")
    assert not any(hasattr(protocol, name) for name in forbidden)
