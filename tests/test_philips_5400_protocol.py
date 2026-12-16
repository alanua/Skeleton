import zlib

import pytest

from integrations.philips_5400_protocol import (
    CRCByteOrder,
    Philips5400Decoder,
    ReferenceVariant,
    crc32_ieee,
)


def frame(command, counter, body=b"", order="little"):
    covered = bytes((command, counter, len(body))) + body
    return b"\xaa\xaa\xaa" + covered + (zlib.crc32(covered) & 0xFFFFFFFF).to_bytes(4, order) + b"\x55"


def decode_one(raw, variant=ReferenceVariant.MARKOBEL_5400_0C, **kwargs):
    result = Philips5400Decoder(variant, **kwargs).feed(raw, direction="rx", timestamp=10)
    assert not result.diagnostics
    assert len(result.frames) == 1
    return result.frames[0]


def test_standard_crc_and_fixed_independent_fixture():
    assert crc32_ieee(b"123456789") == 0xCBF43926
    raw = bytes.fromhex("aaaaaa90010a0102030405060708090aa9eeb9a455")
    parsed = decode_one(raw, ReferenceVariant.OLD_5400_0A)
    assert parsed.crc == 0xA4B9EEA9
    assert parsed.raw == raw


def test_both_recipe_widths_and_cross_variant_rejection():
    old_body = bytes.fromhex("11020344550634127856")
    old = decode_one(frame(0x90, 7, old_body), ReferenceVariant.OLD_5400_0A)
    assert old.semantic["type_tuple_raw"] == (0x11, 0x44, 0x55)
    assert old.semantic["first_nominal_volume"] == 0x1234
    assert old.semantic["second_nominal_volume"] == 0x5678
    assert "extra_water" in old.semantic["second_volume_semantics"]
    assert old.semantic["drink_candidates"] == []  # duplicate IDs stay ambiguous

    new_body = bytes.fromhex("210201aabb0334127856ccdd")
    new = decode_one(frame(0x90, 8, new_body))
    assert new.semantic["kind"] == "recipe_new"
    assert new.semantic["foam_indication_raw"] == 3
    assert new.semantic["unknown_constants_raw"] == b"\xaa\xbb"
    assert decode_one(frame(0x90, 1, new_body), ReferenceVariant.OLD_5400_0A).semantic["kind"] == "recipe_width_mismatch"
    assert decode_one(frame(0x90, 1, old_body)).semantic["kind"] == "recipe_width_mismatch"


def test_unknown_recipe_flag_and_unverified_variant_have_no_claims():
    body = bytes.fromhex("21997faabb0334127856ccdd")
    parsed = decode_one(frame(0x90, 0, body))
    assert parsed.semantic["extra_shot_known"] is False
    assert parsed.semantic["bean_code_raw"] == 0x99
    unknown = decode_one(frame(0x90, 0, body), ReferenceVariant.EP5547_90_UNKNOWN)
    assert unknown.semantic == {"kind": "unknown_command", "raw_body": body, "capabilities_verified": False}


def test_crc_byte_order_is_strict_and_explicit():
    little = frame(0xB5, 1, b"abc", "little")
    big = frame(0xB5, 1, b"abc", "big")
    assert decode_one(little).crc_byte_order is CRCByteOrder.LITTLE
    rejected = Philips5400Decoder(ReferenceVariant.MARKOBEL_5400_0C).feed(big, direction="rx")
    assert rejected.frames == []
    assert any(d.code == "bad_crc" for d in rejected.diagnostics)
    assert decode_one(big, crc_byte_order="big").crc_byte_order is CRCByteOrder.BIG
    rejected_other = Philips5400Decoder(ReferenceVariant.MARKOBEL_5400_0C, crc_byte_order="big").feed(little, direction="rx")
    assert rejected_other.frames == []


@pytest.mark.parametrize("split", range(1, 23))
def test_every_split_of_a_frame(split):
    raw = frame(0x90, 4, bytes(range(12)))
    decoder = Philips5400Decoder(ReferenceVariant.MARKOBEL_5400_0C)
    first = decoder.feed(raw[:split], direction="rx")
    second = decoder.feed(raw[split:], direction="rx")
    assert first.frames + second.frames == ([second.frames[0]] if second.frames else first.frames)
    assert len(first.frames) + len(second.frames) == 1


def test_multiple_frames_embedded_markers_long_bb_and_directions():
    body = bytearray(range(200))
    body[10:13] = b"\xaa\xaa\xaa"
    body[20] = 0x55
    body[29] = 0x14
    one = frame(0xBB, 0xFF, body)
    two = frame(0xB5, 0, b"tail")
    decoder = Philips5400Decoder(ReferenceVariant.MARKOBEL_5400_0C)
    rx = decoder.feed(one + two, direction="rx")
    tx = decoder.feed(frame(0xB5, 9, b"tx"), direction="tx")
    assert [f.command for f in rx.frames] == [0xBB, 0xB5]
    assert rx.frames[0].semantic["warning_candidate"] == "beans_empty"
    assert tx.frames[0].capture_direction == "tx"


def test_noise_bounds_and_recovery_from_crc_trailer_and_incomplete_length():
    good = frame(0xB5, 2, b"ok")
    corrupt = bytearray(frame(0xB5, 1, b"bad")); corrupt[-2] ^= 1
    bad_trailer = frame(0xB5, 1, b"x")[:-1] + b"\x54"
    impossible_prefix = b"\xaa\xaa\xaa\xb5\x01\xfa junk "
    decoder = Philips5400Decoder(ReferenceVariant.MARKOBEL_5400_0C, max_buffer=266)
    result = decoder.feed(b"n" * 400 + corrupt + bad_trailer + impossible_prefix + good, direction="rx")
    assert [f.body for f in result.frames] == [b"ok"]
    codes = {d.code for d in result.diagnostics}
    assert {"buffer_limit", "bad_crc", "bad_trailer", "incomplete_resync"} <= codes


def test_missing_tail_partial_header_and_d5_crc16_are_explicit():
    decoder = Philips5400Decoder(ReferenceVariant.OLD_5400_0A)
    decoder.feed(b"noise\xaa\xaa", direction="a")
    final = decoder.finalize(direction="a")
    assert final.diagnostics[-1].code == "truncated"
    d5 = Philips5400Decoder(ReferenceVariant.OLD_5400_0A)
    rejected = d5.feed(b"\xd5\x01\x02\x55", direction="a")
    assert rejected.frames == []
    assert rejected.diagnostics[0].code == "unsupported_d5_crc16"


def test_mainboard_warning_unknowns_and_minimum_lengths():
    main = decode_one(frame(0xB0, 3, bytes((9, 0, 0, 0xC2))))
    assert main.semantic["state_raw"] == 9
    assert main.semantic["water_issue"] and main.semantic["tray_or_bin_open"]
    assert main.semantic["unknown_warning_bits"] == 2
    assert decode_one(frame(0xB0, 3, b"x")).semantic["kind"] == "mainboard_truncated"
    warning = decode_one(frame(0xBB, 4, b"\x00" * 29 + b"\x99"))
    assert warning.semantic["warning_code_raw"] == 0x99
    assert warning.semantic["warning_candidate"] is None
    assert decode_one(frame(0xBB, 4, b"short")).semantic["kind"] == "warning_truncated"
    assert decode_one(frame(0xB5, 4, b"anything")).semantic["kind"] == "b5_unknown"


def test_counter_wrap_keepalive_separation_stale_and_duplicate_annotations():
    decoder = Philips5400Decoder(ReferenceVariant.MARKOBEL_5400_0C, duplicate_window=2, freshness_ttl=5)
    f255 = decoder.feed(frame(0xB5, 255), direction="rx", timestamp=10, now=10).frames[0]
    f0 = decoder.feed(frame(0xB5, 0), direction="rx", timestamp=11, now=11).frames[0]
    ff = decoder.feed(frame(0xFF, 0), direction="rx", timestamp=12, now=12).frames[0]
    fe = decoder.feed(frame(0xFE, 0), direction="rx", timestamp=12, now=12).frames[0]
    assert (f255.counter, f0.counter) == (255, 0)
    assert ff.semantic["channel"] == 0xFF and fe.semantic["channel"] == 0xFE
    assert "acknowledged_brew" not in ff.semantic
    raw = frame(0xB5, 9, b"same")
    first = decoder.feed(raw, direction="tx", timestamp=1, now=10).frames[0]
    second = decoder.feed(raw, direction="tx", timestamp=2, now=2).frames[0]
    other_direction = decoder.feed(raw, direction="rx", timestamp=2, now=2).frames[0]
    assert first.stale is True and first.duplicate is False
    assert second.stale is False and second.duplicate is True
    assert other_direction.duplicate is False


def test_declared_metadata_and_unknown_command_preserved():
    raw = frame(0x42, 0x77, b"\x01\x02")
    parsed = Philips5400Decoder(ReferenceVariant.OLD_5400_0A, revision="capture-r1").feed(
        raw, direction="machine-to-panel", timestamp=123.5
    ).frames[0]
    assert (parsed.revision, parsed.timestamp, parsed.command, parsed.counter, parsed.declared_length) == (
        "capture-r1", 123.5, 0x42, 0x77, 2
    )
    assert parsed.semantic["kind"] == "unknown_command"
    assert parsed.body == b"\x01\x02" and parsed.raw == raw
