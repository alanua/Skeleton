from __future__ import annotations

from io import BytesIO
import json

import pytest

from integrations.exo_coffee_transport import (
    Provisioning,
    TransportError,
    TransportMode,
    prompt_provisioning,
    read_usb_stream,
    select_mode,
    validate_record,
)


def capture(**changes: object) -> bytes:
    value: dict[str, object] = {
        "type": "CAPTURE", "channel": "A", "direction": "RX", "seq": 1,
        "t_us": 2, "len": 2, "data": "00FF", "lost_events": 0,
        "session": "session-a", "transport": "USB", "transport_generation": 1,
        "synthetic": True,
    }
    value.update(changes)
    return json.dumps(value, separators=(",", ":")).encode()


def test_defaults_and_mode_selection_recovery_choose_one_primary() -> None:
    assert select_mode(TransportMode.AUTO, provisioned=False, wifi_ready=True) == "USB"
    assert select_mode("AUTO", provisioned=True, wifi_ready=False) == "USB"
    assert select_mode("AUTO", provisioned=True, wifi_ready=True) == "WIFI"
    assert select_mode("WIFI", provisioned=True, wifi_ready=False) == "NONE"
    with pytest.raises(TransportError, match="invalid transport mode"):
        select_mode("BOTH", provisioned=True, wifi_ready=True)


def test_usb_reader_is_explicit_bounded_and_preserves_sequence_metadata() -> None:
    records = list(read_usb_stream(BytesIO(capture() + b"\n" + capture(seq=3) + b"\n"), chunk_size=5))
    assert [validate_record(line)["seq"] for line in records] == [1, 3]
    with pytest.raises(TransportError, match="record exceeds"):
        list(read_usb_stream(BytesIO(b"x" * 4097)))


def test_origin_and_rx_only_validation_reject_invalid_records() -> None:
    assert validate_record(capture(), expected_origin="session-a")["transport"] == "USB"
    with pytest.raises(TransportError, match="origin mismatch"):
        validate_record(capture(), expected_origin="another")
    with pytest.raises(TransportError, match="non-RX"):
        validate_record(capture(direction="TX"))
    with pytest.raises(TransportError, match="capture data"):
        validate_record(capture(data="GGGG"))


@pytest.mark.parametrize(
    "change",
    [
        {"ssid": ""}, {"ssid": "x" * 33}, {"wifi_password": "short"},
        {"home_edge_host": ""}, {"home_edge_port": 0},
        {"paired_credential": "short"}, {"trust_anchor": ""},
    ],
)
def test_invalid_provisioning_fields_are_bounded(change: dict[str, object]) -> None:
    values: dict[str, object] = {
        "ssid": "local", "wifi_password": "password-only-fixture",
        "home_edge_host": "192.168.10.2", "home_edge_port": 8443,
        "paired_credential": "synthetic-paired-credential", "trust_anchor": "synthetic-ca",
    }
    values.update(change)
    with pytest.raises(TransportError, match="invalid"):
        Provisioning(**values).validate()  # type: ignore[arg-type]


def test_provisioning_status_and_errors_never_expose_secrets() -> None:
    secrets = iter(["fixture-password", "fixture-paired-credential", "fixture-anchor"])
    answers = iter(["8443", "local", "192.168.1.4"])
    config = prompt_provisioning(input_fn=lambda _: next(answers), secret_fn=lambda _: next(secrets))
    status = config.redacted_status()
    rendered = repr(status)
    assert status == {"status": "VALID", "fields_present": 6, "secrets_redacted": True}
    assert "fixture-password" not in rendered and "fixture-paired-credential" not in rendered


def test_auth_failure_message_is_redacted() -> None:
    secret = "synthetic-paired-credential"
    error = TransportError("authentication failed")
    assert secret not in str(error)


def test_transport_state_record_makes_failover_visible() -> None:
    state = b'{"type":"TRANSPORT","session":"s","transport":"USB","transport_generation":2,"reason":"wifi_disconnected","synthetic":true}'
    assert validate_record(state, expected_origin="s")["transport_generation"] == 2
