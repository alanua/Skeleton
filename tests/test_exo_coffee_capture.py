from __future__ import annotations

import json

import pytest

from integrations.exo_coffee_capture import (
    MAX_UINT32,
    MAX_UINT64,
    CaptureDecodeError,
    CaptureReceiver,
    decode_record,
    iter_records,
)


def wire(value: dict[str, object]) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode()


def status(**changes: object) -> bytes:
    value: dict[str, object] = {
        "type": "HELLO",
        "device": "EXO_COFFEE_SNIFFER_V2",
        "protocol": 2,
        "capture_enabled": True,
        "synthetic": True,
        "firmware_build": "synthetic-test-build",
        "baud": 115200,
        "channels": {
            "A": {"next_seq": 0, "lost_events": 0, "events": 0},
            "B": {"next_seq": 0, "lost_events": 0, "events": 0},
        },
    }
    value.update(changes)
    return wire(value)


def capture(**changes: object) -> bytes:
    value: dict[str, object] = {
        "type": "CAPTURE",
        "channel": "A",
        "seq": 1,
        "t_us": 20,
        "len": 3,
        "hex": "007fFF",
        "lost_events": 0,
        "synthetic": True,
    }
    value.update(changes)
    return wire(value)


def test_real_bench_v1_shape_uses_exact_firmware_fields() -> None:
    illustrative = b'{"type":"HEARTBEAT","device":"EXO_COFFEE_BENCH_V1","capture_enabled":false,"uptime_ms":14098}'
    assert decode_record(illustrative)["capture_enabled"] is False


def test_v2_status_direct_contract_and_additive_transport_metadata() -> None:
    record = decode_record(status(session="s1", transport="USB", transport_generation=2))
    assert record["protocol"] == 2
    assert record["channels"]["B"]["events"] == 0  # type: ignore[index]
    for invented in ("version", "data", "direction"):
        assert invented not in record


def test_capture_and_loss_use_hex_and_preserve_logical_source() -> None:
    receiver = CaptureReceiver()
    record = receiver.accept(capture(seq=MAX_UINT64, channel="B"))
    assert record.source_channel == "B"
    assert record.raw["hex"] == "007fFF"
    loss = decode_record(wire({
        "type": "LOSS", "channel": "A", "seq": 2, "t_us": 21,
        "lost_events": MAX_UINT32, "reason": "output_backpressure", "synthetic": True,
    }))
    assert loss["reason"] == "output_backpressure"


def test_sequence_gaps_regressions_and_new_sessions_are_distinct() -> None:
    receiver = CaptureReceiver()
    assert receiver.accept(capture(seq=2, session="one")).sequence_event == "session_started"
    gap = receiver.accept(capture(seq=5, session="one"))
    assert (gap.sequence_event, gap.sequence_gap) == ("gap", 2)
    assert receiver.accept(capture(seq=4, session="one")).sequence_event == "regression"
    assert receiver.accept(capture(seq=0, session="two")).sequence_event == "new_session"


def test_synthetic_and_real_are_not_silently_mixed() -> None:
    receiver = CaptureReceiver()
    receiver.accept(capture(session="one", synthetic=True))
    with pytest.raises(CaptureDecodeError, match="cannot share"):
        receiver.accept(capture(session="one", synthetic=False, seq=2))
    assert receiver.accept(capture(session="two", synthetic=False, seq=0)).sequence_event == "new_session"


@pytest.mark.parametrize(
    "line,match",
    [
        (b'{"type":"CAPTURE","type":"LOSS"}', "duplicate"),
        (b'{"type":"CAPTURE","channel":"A","seq":NaN}', "non-finite"),
        (capture(seq=True), "seq"),
        (capture(seq=MAX_UINT64 + 1), "seq"),
        (capture(t_us=-1), "t_us"),
        (capture(len=0, hex=""), "len"),
        (capture(len=2, hex="GGGG"), "hex"),
        (capture(len=2, hex="00  "), "hex"),
        (wire({"type": "CAPTURE", "channel": "A", "seq": 1, "t_us": 20,
               "len": 3, "data": "007fFF", "lost_events": 0, "synthetic": True}), "hex"),
    ],
)
def test_strict_wire_rejections(line: bytes, match: str) -> None:
    with pytest.raises(CaptureDecodeError, match=match):
        decode_record(line)


def test_pathological_nesting_and_recoverable_bounded_iteration() -> None:
    nested = b'{"x":' * 13 + b"0" + b"}" * 13
    results = list(iter_records([nested, capture(), capture(seq=2)], limit=2))
    assert results[0].error is not None
    assert results[1].record is not None
    assert len(results) == 2


def test_timestamp_must_be_monotonic_within_channel_and_session() -> None:
    receiver = CaptureReceiver()
    receiver.accept(capture(session="one", t_us=20))
    with pytest.raises(CaptureDecodeError, match="t_us regressed"):
        receiver.accept(capture(session="one", seq=2, t_us=19))
    assert receiver.accept(capture(session="two", seq=0, t_us=1)).sequence_event == "new_session"


def test_unknown_capture_bytes_are_only_bytes_not_espresso_state() -> None:
    record = decode_record(capture(hex="010203"))
    assert set(record).isdisjoint({"espresso_state", "brew_state", "direction"})
