from __future__ import annotations

from io import BytesIO
import json

import pytest

from integrations.exo_coffee_capture import (
    DecodeError,
    DecodedRecord,
    NDJSONDecoder,
    iter_exo_coffee_stream,
)


def line(**overrides: object) -> bytes:
    record: dict[str, object] = {
        "type": "CAPTURE",
        "channel": "A",
        "seq": 1,
        "t_us": 10,
        "len": 2,
        "data": "00fF",
        "direction": "RX",
        "lost_events": 0,
        "synthetic": True,
    }
    record.update(overrides)
    return json.dumps(record, separators=(",", ":")).encode() + b"\n"


def test_incremental_split_preserves_raw_line_bytes_fields_and_binary() -> None:
    decoder = NDJSONDecoder()
    wire = line(extra={"future": 1})
    assert decoder.feed(wire[:7]) == []
    events = decoder.feed(wire[7:])
    record = events[0]
    assert isinstance(record, DecodedRecord)
    assert record.raw_line == wire[:-1]
    assert record.raw_bytes == b"\x00\xff"
    assert record.fields["data"] == "00fF"
    assert record.fields["extra"] == {"future": 1}
    assert record.fields["direction"] == "RX"


def test_malformed_and_oversize_lines_resynchronize() -> None:
    decoder = NDJSONDecoder(max_line_bytes=128)
    events = decoder.feed(b"{bad}\n" + b"x" * 140 + b"\n" + line(data="aa", len=1))
    assert [event.code for event in events[:2] if isinstance(event, DecodeError)] == [
        "malformed_json",
        "line_too_large",
    ]
    assert isinstance(events[2], DecodedRecord)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"len": 0, "data": ""}, "invalid_len"),
        ({"len": 129, "data": "aa" * 129}, "invalid_length"),
        ({"len": 2, "data": "aa"}, "hex_length_mismatch"),
        ({"len": 1, "data": "zz"}, "invalid_hex"),
        ({"len": True, "data": "aa"}, "invalid_len"),
        ({"direction": "in"}, "invalid_direction"),
    ],
)
def test_capture_validation(change: dict[str, object], code: str) -> None:
    event = NDJSONDecoder().feed(line(**change))[0]
    assert isinstance(event, DecodeError)
    assert event.code == code


def test_sequence_gap_wrap_reset_timestamps_and_independent_channels() -> None:
    decoder = NDJSONDecoder()
    first = decoder.feed(line(seq=1, t_us=10))[0]
    gap = decoder.feed(line(seq=4, t_us=11))[0]
    other = decoder.feed(line(channel="B", seq=9, t_us=1, direction="TX"))[0]
    reset = decoder.feed(line(seq=2, t_us=9))[0]
    assert isinstance(first, DecodedRecord)
    assert isinstance(gap, DecodedRecord) and gap.sequence_gap == 2
    assert gap.anomalies == ("sequence_gap",)
    assert isinstance(other, DecodedRecord) and other.anomalies == ()
    assert isinstance(reset, DecodedRecord)
    assert reset.anomalies == ("sequence_reset", "timestamp_regression")

    wrap_decoder = NDJSONDecoder()
    wrap_decoder.feed(line(seq=(1 << 32) - 1))
    wrapped = wrap_decoder.feed(line(seq=0, t_us=11))[0]
    assert isinstance(wrapped, DecodedRecord)
    assert "sequence_wrap" in wrapped.anomalies


def test_loss_counter_and_loss_event_do_not_fabricate_lost_bytes() -> None:
    decoder = NDJSONDecoder()
    decoder.feed(line(lost_events=2))
    capture = decoder.feed(line(seq=2, t_us=11, lost_events=5))[0]
    loss = decoder.feed(
        line(type="LOSS", seq=3, t_us=12, lost_events=6, reason="capture_disabled")
    )[0]
    assert isinstance(capture, DecodedRecord)
    assert capture.lost_events_delta == 3
    assert "data_discontinuity" in capture.anomalies
    assert capture.raw_bytes == b"\x00\xff"
    assert isinstance(loss, DecodedRecord)
    assert loss.lost_events_delta == 1
    assert loss.raw_bytes is None
    assert "lost_bytes" not in loss.fields


def test_overflow_loss_event_is_preserved_without_protocol_inference() -> None:
    event = NDJSONDecoder().feed(
        line(type="LOSS", seq=7, t_us=99, lost_events=12, reason="event_queue_overflow")
    )[0]
    assert isinstance(event, DecodedRecord)
    assert event.fields["reason"] == "event_queue_overflow"
    assert event.fields["lost_events"] == 12
    assert event.raw_bytes is None
    assert event.anomalies == ("data_discontinuity",)


def test_synthetic_and_real_records_cannot_mix_silently() -> None:
    decoder = NDJSONDecoder()
    assert isinstance(decoder.feed(line(synthetic=True))[0], DecodedRecord)
    error = decoder.feed(line(seq=2, synthetic=False))[0]
    assert isinstance(error, DecodeError)
    assert error.code == "mixed_provenance"


@pytest.mark.parametrize("record_type", ["HELLO", "HEARTBEAT"])
def test_sniffer_control_records(record_type: str) -> None:
    wire = json.dumps(
        {
            "type": record_type,
            "protocol": "EXO_COFFEE_SNIFFER_V2",
            "version": 2,
            "capture_enabled": False,
            "synthetic": True,
            "future": "preserved",
        }
    ).encode() + b"\n"
    event = NDJSONDecoder().feed(wire)[0]
    assert isinstance(event, DecodedRecord)
    assert event.fields["capture_enabled"] is False
    assert event.fields["future"] == "preserved"


def test_prior_bench_diagnostic_schema_is_recognized() -> None:
    wire = b'{"type":"HEARTBEAT","protocol":"EXO_COFFEE_BENCH_V1","version":1,"verified":true,"synthetic":true}\n'
    event = NDJSONDecoder().feed(wire)[0]
    assert isinstance(event, DecodedRecord)
    assert event.fields["verified"] is True


def test_control_boolean_fields_are_strict() -> None:
    wire = b'{"type":"HELLO","protocol":"EXO_COFFEE_SNIFFER_V2","version":2,"capture_enabled":1}\n'
    event = NDJSONDecoder().feed(wire)[0]
    assert isinstance(event, DecodeError)
    assert event.code == "invalid_capture_enabled"


def test_stream_api_is_local_bounded_and_reports_unterminated_input() -> None:
    records = list(iter_exo_coffee_stream(BytesIO(line()), chunk_size=3))
    assert len(records) == 1 and isinstance(records[0], DecodedRecord)
    error = list(iter_exo_coffee_stream(BytesIO(line()[:-1])))[0]
    assert isinstance(error, DecodeError)
    assert error.code == "unterminated_line"
    with pytest.raises(ValueError):
        list(iter_exo_coffee_stream(BytesIO(b""), chunk_size=65537))


def test_invalid_chunk_type_size_and_strict_integer_types() -> None:
    decoder = NDJSONDecoder(max_chunk_bytes=8)
    with pytest.raises(TypeError):
        decoder.feed("not bytes")  # type: ignore[arg-type]
    assert decoder.feed(b"123456789")[0].code == "chunk_too_large"  # type: ignore[union-attr]
    event = NDJSONDecoder().feed(line(seq=True))[0]
    assert isinstance(event, DecodeError) and event.code == "invalid_seq"


def test_caller_selected_output_bound_discards_to_a_safe_line_boundary() -> None:
    decoder = NDJSONDecoder(max_events_per_feed=2)
    events = decoder.feed(b"{}\n{}\nignored\n")
    assert len(events) == 2
    assert isinstance(events[-1], DecodeError) and events[-1].code == "output_limit"
    recovered = decoder.feed(line())
    assert len(recovered) == 1 and isinstance(recovered[0], DecodedRecord)
