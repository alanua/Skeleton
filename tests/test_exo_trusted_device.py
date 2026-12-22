from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from core.exo_trusted_device import TrustedDeviceError, TrustedDeviceStore
from scripts.transform_exo_trusted_device import transform_panel, transform_server


ORIGIN = "https://panel.example.test"


class Clock:
    def __init__(self) -> None:
        self.value = 1_800_000_000

    def __call__(self) -> float:
        return self.value


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> TrustedDeviceStore:
    return TrustedDeviceStore(tmp_path / "trusted.sqlite", origin=ORIGIN, clock=clock)


def enroll(store: TrustedDeviceStore) -> tuple[str, str, int]:
    return store.enroll(
        label="synthetic iPad", request_origin=ORIGIN, secure_channel=True,
        operator_session_valid=True, operator_reauthenticated=True,
    )


def test_secure_explicit_enrollment_recovery_readback_contract_and_restart(store, clock) -> None:
    enrollment_id, token, _ = enroll(store)
    challenge = store.issue_challenge(grant_token=token)
    recovered = store.recover(
        challenge=challenge, grant_token=token, request_origin=ORIGIN, secure_channel=True
    )
    restarted = TrustedDeviceStore(store.path, origin=ORIGIN, clock=clock)
    assert restarted.renew_session(session_id=recovered.session_id, request_origin=ORIGIN) == recovered
    restarted.revoke(enrollment_id=enrollment_id, request_origin=ORIGIN, operator_session_valid=True)
    with pytest.raises(TrustedDeviceError, match="session_invalid_or_expired"):
        restarted.renew_session(session_id=recovered.session_id, request_origin=ORIGIN)


def test_http_refuses_durable_grant_but_existing_session_renewal_is_supported(tmp_path, clock) -> None:
    http = TrustedDeviceStore(tmp_path / "http.sqlite", origin="http://panel.test", clock=clock)
    with pytest.raises(TrustedDeviceError, match="secure_enrollment_unavailable"):
        http.enroll(
            label="synthetic iPad", request_origin="http://panel.test", secure_channel=False,
            operator_session_valid=True, operator_reauthenticated=True,
        )
    # Synthetic legacy authenticated session: rolling renewal itself does not
    # mint a durable grant and remains bounded by the current auth cookie.
    with http._connect() as db:
        db.execute("INSERT INTO sessions VALUES(?,?,?,?,?)", ("legacy", None, int(clock()), int(clock()) + 10, None))
    assert http.renew_session(session_id="legacy", request_origin="http://panel.test").expires_at > int(clock())


@pytest.mark.parametrize("bad_origin", ["", "https://evil.test", "https://panel.example.test.evil"])
def test_origin_is_exact_and_spoof_signals_are_irrelevant(store, bad_origin) -> None:
    _enrollment, token, _ = enroll(store)
    challenge = store.issue_challenge(grant_token=token)
    with pytest.raises(TrustedDeviceError, match="origin_required"):
        store.recover(challenge=challenge, grant_token=token, request_origin=bad_origin, secure_channel=True)


def test_untrusted_or_storage_lost_client_cannot_use_pending_challenge(store) -> None:
    _enrollment, token, _ = enroll(store)
    bound = store.issue_challenge(grant_token=token)
    with pytest.raises(TrustedDeviceError, match="operator_reenrollment_required"):
        store.recover(challenge=bound, grant_token="", request_origin=ORIGIN, secure_channel=True)
    unbound = store.issue_challenge()
    with pytest.raises(TrustedDeviceError, match="challenge_invalid_or_expired"):
        store.recover(challenge=unbound, grant_token=token, request_origin=ORIGIN, secure_channel=True)


def test_expired_challenge_grant_and_session_fail_closed(store, clock) -> None:
    _enrollment, token, grant_expiry = enroll(store)
    challenge = store.issue_challenge(grant_token=token)
    clock.value += store.challenge_ttl + 1
    with pytest.raises(TrustedDeviceError, match="challenge_invalid_or_expired"):
        store.recover(challenge=challenge, grant_token=token, request_origin=ORIGIN, secure_channel=True)
    clock.value = grant_expiry + 1
    with pytest.raises(TrustedDeviceError, match="operator_reenrollment_required"):
        store.recover(challenge=challenge, grant_token=token, request_origin=ORIGIN, secure_channel=True)


def test_challenge_is_one_time_under_concurrent_clients(store) -> None:
    _enrollment, token, _ = enroll(store)
    challenge = store.issue_challenge(grant_token=token)

    def attempt():
        try:
            return store.recover(challenge=challenge, grant_token=token, request_origin=ORIGIN, secure_channel=True)
        except TrustedDeviceError as error:
            return str(error)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _n: attempt(), range(2)))
    assert sum(not isinstance(result, str) for result in results) == 1
    assert sum(isinstance(result, str) for result in results) == 1


def test_renewal_slides_only_near_expiry(store, clock) -> None:
    _enrollment, token, _ = enroll(store)
    recovered = store.recover(
        challenge=store.issue_challenge(grant_token=token), grant_token=token,
        request_origin=ORIGIN, secure_channel=True,
    )
    assert store.renew_session(session_id=recovered.session_id, request_origin=ORIGIN).expires_at == recovered.expires_at
    clock.value = recovered.expires_at - store.activity_window
    assert store.renew_session(session_id=recovered.session_id, request_origin=ORIGIN).expires_at > recovered.expires_at


def test_transformers_are_anchor_guarded_and_idempotent() -> None:
    panel = transform_panel("<html></body>", "</body>", "safe();")
    assert panel.count('data-skeleton-integration="exo-trusted-device-v1"') == 1
    assert transform_panel(panel, "missing", "safe();") == panel
    server = transform_server("ROUTES\n", "ROUTES", "register_safe_routes()")
    assert server.count("# skeleton-integration: exo-trusted-device-v1") == 1
    with pytest.raises(ValueError, match="exactly once"):
        transform_server("ROUTES ROUTES", "ROUTES", "x")


def test_cli_checks_both_hashes_before_creating_output(tmp_path: Path) -> None:
    panel, server = tmp_path / "panel.html", tmp_path / "server.py"
    panel.write_text("<html></body>", encoding="utf-8")
    server.write_text("ROUTES\n", encoding="utf-8")
    js, adapter = tmp_path / "panel.js", tmp_path / "adapter.py"
    js.write_text("safe();", encoding="utf-8"); adapter.write_text("register_safe_routes()", encoding="utf-8")
    manifest = {
        "panel": {"source": str(panel), "output": str(tmp_path / "out.html"), "sha256": hashlib.sha256(panel.read_bytes()).hexdigest(), "anchor": "</body>", "integration": str(js)},
        "server": {"source": str(server), "output": str(tmp_path / "out.py"), "sha256": "0" * 64, "anchor": "ROUTES", "integration": str(adapter)},
    }
    manifest_path = tmp_path / "manifest.json"; manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "scripts/transform_exo_trusted_device.py", "--manifest", str(manifest_path)],
        text=True, capture_output=True, check=False,
    )
    assert result.returncode != 0
    assert not (tmp_path / "out.html").exists()
    assert not (tmp_path / "out.py").exists()


def test_es5_fragment_has_no_credentials_reload_loop_or_alarm_overlap() -> None:
    text = Path("config/exo_trusted_device/panel_recovery.js").read_text(encoding="utf-8")
    assert "withCredentials = true" in text
    assert 'data.state === "pair_required"' in text
    assert "/api/session/readback" in text
    assert "location.reload" not in text
    assert "localStorage" not in text and "sessionStorage" not in text
    assert "=>" not in text and "const " not in text and "let " not in text
    assert "alarm" not in text.lower()
