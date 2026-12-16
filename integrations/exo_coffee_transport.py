"""Explicit, bounded host transports for EXO Coffee protocol-v2 NDJSON.

Importing this module opens no serial device, socket, or listener. Callers supply an
already-open USB binary stream, or explicitly construct and start a private TLS
receiver using local certificate files. Secret material is never represented in
status objects or exception text.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import getpass
import hmac
import ipaddress
import json
from pathlib import Path
import socket
import ssl
from typing import BinaryIO, Callable, Iterator, Mapping, TextIO

MAX_LINE_BYTES = 4096
MAX_PACKET_BYTES = 65536
MAX_CAPTURE_BYTES = 128
MAX_SSID_BYTES = 32
MAX_PASSWORD_BYTES = 64
MAX_HOST_BYTES = 253
MAX_CREDENTIAL_BYTES = 128
MAX_TRUST_ANCHOR_BYTES = 2048


class TransportMode(str, Enum):
    USB = "USB"
    WIFI = "WIFI"
    AUTO = "AUTO"


class TransportError(ValueError):
    """Public error whose message never contains supplied data or credentials."""


@dataclass(frozen=True)
class TransportStatus:
    origin: str
    authenticated: bool
    state: str


@dataclass(frozen=True)
class Provisioning:
    ssid: str
    wifi_password: str
    home_edge_host: str
    home_edge_port: int
    paired_credential: str
    trust_anchor: str

    def validate(self) -> None:
        _bounded_text("ssid", self.ssid, 1, MAX_SSID_BYTES)
        _bounded_text("wifi_password", self.wifi_password, 8, MAX_PASSWORD_BYTES)
        _bounded_text("home_edge_host", self.home_edge_host, 1, MAX_HOST_BYTES)
        if not isinstance(self.home_edge_port, int) or isinstance(self.home_edge_port, bool) or not 1 <= self.home_edge_port <= 65535:
            raise TransportError("invalid home_edge_port")
        _bounded_text("paired_credential", self.paired_credential, 16, MAX_CREDENTIAL_BYTES)
        _bounded_text("trust_anchor", self.trust_anchor, 1, MAX_TRUST_ANCHOR_BYTES)

    def redacted_status(self) -> Mapping[str, object]:
        return {"status": "VALID", "fields_present": 6, "secrets_redacted": True}


def select_mode(requested: TransportMode | str, *, provisioned: bool, wifi_ready: bool) -> str:
    """Select one primary transport; AUTO never emits to both."""
    try:
        mode = TransportMode(requested)
    except (TypeError, ValueError) as exc:
        raise TransportError("invalid transport mode") from exc
    if mode is TransportMode.USB or not provisioned:
        return "USB"
    if mode is TransportMode.WIFI:
        return "WIFI" if wifi_ready else "NONE"
    return "WIFI" if wifi_ready else "USB"


def read_usb_stream(stream: BinaryIO, *, chunk_size: int = 4096) -> Iterator[bytes]:
    """Read complete bounded NDJSON lines from an explicitly opened USB stream."""
    if not isinstance(chunk_size, int) or isinstance(chunk_size, bool) or not 1 <= chunk_size <= MAX_PACKET_BYTES:
        raise TransportError("invalid chunk_size")
    yield from _iter_lines(stream, chunk_size=chunk_size)


def validate_record(line: bytes, *, expected_origin: str | None = None) -> Mapping[str, object]:
    """Validate bounds, v2 identity, capture data, and optional session origin."""
    if not isinstance(line, bytes) or not line or len(line) > MAX_LINE_BYTES:
        raise TransportError("invalid record size")
    try:
        value = json.loads(line)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TransportError("invalid NDJSON record") from exc
    if not isinstance(value, dict):
        raise TransportError("record must be an object")
    kind = value.get("type")
    if kind not in {"HELLO", "HEARTBEAT", "CAPTURE", "LOSS", "TRANSPORT"}:
        raise TransportError("invalid record type")
    session = value.get("session")
    if session is not None and (not isinstance(session, str) or not 1 <= len(session) <= 64):
        raise TransportError("invalid session")
    if expected_origin is not None and session != expected_origin:
        raise TransportError("origin mismatch")
    if kind in {"HELLO", "HEARTBEAT"}:
        if value.get("protocol") != "EXO_COFFEE_SNIFFER_V2" or value.get("version") != 2:
            raise TransportError("invalid protocol identity")
    if kind in {"CAPTURE", "LOSS"}:
        if value.get("channel") not in {"A", "B"}:
            raise TransportError("invalid channel")
        for field in ("seq", "t_us", "lost_events"):
            item = value.get(field)
            if not isinstance(item, int) or isinstance(item, bool) or item < 0:
                raise TransportError(f"invalid {field}")
    if kind == "CAPTURE":
        length, data = value.get("len"), value.get("data")
        if not isinstance(length, int) or isinstance(length, bool) or not 1 <= length <= MAX_CAPTURE_BYTES:
            raise TransportError("invalid capture length")
        if not isinstance(data, str) or len(data) != length * 2:
            raise TransportError("invalid capture data")
        try:
            bytes.fromhex(data)
        except ValueError as exc:
            raise TransportError("invalid capture data") from exc
        if value.get("direction") != "RX":
            raise TransportError("non-RX capture rejected")
    return value


@dataclass(frozen=True)
class TLSReceiverConfig:
    bind_address: str
    port: int
    certificate_file: Path
    private_key_file: Path
    client_ca_file: Path
    paired_credential: str
    accept_timeout: float = 1.0
    read_timeout: float = 1.0

    def validate(self) -> None:
        try:
            address = ipaddress.ip_address(self.bind_address)
        except ValueError as exc:
            raise TransportError("bind_address must be an explicit IP address") from exc
        if address.is_unspecified or not (address.is_private or address.is_loopback):
            raise TransportError("bind_address must be private or loopback")
        if not isinstance(self.port, int) or isinstance(self.port, bool) or not 1 <= self.port <= 65535:
            raise TransportError("invalid port")
        _bounded_text("paired_credential", self.paired_credential, 16, MAX_CREDENTIAL_BYTES)
        for path in (self.certificate_file, self.private_key_file, self.client_ca_file):
            if not isinstance(path, Path) or not path.is_file():
                raise TransportError("TLS material reference is unavailable")


class LocalTLSReceiver:
    """Explicit local mTLS listener. Construction and import have no network effects."""

    def __init__(self, config: TLSReceiverConfig) -> None:
        config.validate()
        self._config = config
        self._listener: socket.socket | None = None

    def start(self) -> TransportStatus:
        if self._listener is not None:
            raise TransportError("receiver already started")
        listener = socket.socket(socket.AF_INET6 if ":" in self._config.bind_address else socket.AF_INET)
        listener.settimeout(self._config.accept_timeout)
        listener.bind((self._config.bind_address, self._config.port))
        listener.listen(1)
        self._listener = listener
        return TransportStatus("WIFI", False, "LISTENING")

    def receive_once(self) -> tuple[TransportStatus, list[bytes]]:
        if self._listener is None:
            raise TransportError("receiver not started")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_cert_chain(self._config.certificate_file, self._config.private_key_file)
        context.load_verify_locations(self._config.client_ca_file)
        raw, _ = self._listener.accept()
        try:
            with context.wrap_socket(raw, server_side=True) as peer:
                peer.settimeout(self._config.read_timeout)
                auth = _read_bounded_line(peer, MAX_CREDENTIAL_BYTES + 6)
                expected = b"AUTH " + self._config.paired_credential.encode("utf-8")
                if not hmac.compare_digest(auth, expected):
                    raise TransportError("authentication failed")
                lines = list(_iter_lines(peer, chunk_size=4096))
                return TransportStatus("WIFI", True, "RECEIVED"), lines
        except ssl.SSLError as exc:
            raise TransportError("TLS authentication failed") from exc
        finally:
            raw.close()

    def close(self) -> None:
        if self._listener is not None:
            self._listener.close()
            self._listener = None


def prompt_provisioning(*, input_fn: Callable[[str], str] = input,
                        secret_fn: Callable[[str], str] = getpass.getpass) -> Provisioning:
    """Collect local USB provisioning with no secret echo, argv, or environment use."""
    try:
        port = int(input_fn("Home Edge port: "))
    except ValueError as exc:
        raise TransportError("invalid home_edge_port") from exc
    config = Provisioning(
        ssid=input_fn("Local SSID: "),
        wifi_password=secret_fn("WiFi password (hidden): "),
        home_edge_host=input_fn("Private Home Edge host: "),
        home_edge_port=port,
        paired_credential=secret_fn("Paired credential (hidden): "),
        trust_anchor=secret_fn("Pinned trust anchor PEM (hidden): "),
    )
    config.validate()
    return config


def _bounded_text(name: str, value: object, minimum: int, maximum: int) -> None:
    if not isinstance(value, str) or "\x00" in value:
        raise TransportError(f"invalid {name}")
    size = len(value.encode("utf-8"))
    if not minimum <= size <= maximum:
        raise TransportError(f"invalid {name}")


def _read_bounded_line(stream: BinaryIO | ssl.SSLSocket, limit: int) -> bytes:
    line = bytearray()
    while len(line) <= limit:
        byte = stream.read(1) if hasattr(stream, "read") else stream.recv(1)
        if not byte:
            raise TransportError("connection closed before authentication")
        if byte == b"\n":
            return bytes(line).rstrip(b"\r")
        line.extend(byte)
    raise TransportError("authentication packet too large")


def _iter_lines(stream: BinaryIO | ssl.SSLSocket, *, chunk_size: int) -> Iterator[bytes]:
    pending = bytearray()
    while True:
        chunk = stream.read(chunk_size) if hasattr(stream, "read") else stream.recv(chunk_size)
        if not chunk:
            break
        if not isinstance(chunk, bytes) or len(chunk) > MAX_PACKET_BYTES:
            raise TransportError("invalid transport packet")
        pending.extend(chunk)
        while (newline := pending.find(b"\n")) >= 0:
            line = bytes(pending[:newline]).rstrip(b"\r")
            del pending[: newline + 1]
            if not line or len(line) > MAX_LINE_BYTES:
                raise TransportError("invalid record size")
            yield line
        if len(pending) > MAX_LINE_BYTES:
            raise TransportError("record exceeds line bound")
    if pending:
        raise TransportError("unterminated record")
