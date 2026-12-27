"""Source-only service activation boundary: no real systemd or credential access."""
from pathlib import Path
import configparser


ROOT = Path(__file__).resolve().parents[1]
UNIT = ROOT / "ops/systemd/skeleton-mail-operations.service"
INSTALLER = ROOT / "scripts/install_mail_operations_worker.sh"


def test_unit_registers_due_schedule_before_tick_without_runner_scope():
    text = UNIT.read_text(encoding="utf-8")
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read_string(text)
    service = config["Service"]
    assert service["Type"] == "oneshot"
    assert service["User"] == "agent"
    assert " register" in service["ExecStartPre"]
    assert " tick" in service["ExecStart"]
    assert service["UMask"] == "0077"
    assert service["ProtectHome"] == "true"
    assert "/home/agent/.local/state/skeleton-runner" not in text
    assert service["ReadWritePaths"] == (
        "/var/lib/skeleton/mail /var/lib/skeleton/scheduler"
    )
    assert "systemctl" not in text
    assert "SKELETON_MAIL_ACCOUNT" in service["Environment"]


def test_unit_uses_dedicated_encrypted_mail_credentials_only():
    lines = UNIT.read_text(encoding="utf-8").splitlines()
    bindings = [x.partition("=")[2] for x in lines
                if x.startswith("LoadCredentialEncrypted=")]
    assert len(bindings) == 4
    expected = {
        "bitwarden-access-token": "bitwarden-access-token.cred",
        "skeleton-secret-reference-index": "mail-secret-reference-index.cred",
        "mail-pop3-read-approval": "mail-pop3-read-approval.cred",
        "mail-pop3-namespace-key": "mail-pop3-namespace-key.cred",
    }
    for line in bindings:
        name, sep, path = line.partition(":")
        assert sep
        assert name in expected
        assert path.endswith("/" + expected[name])
        assert path.startswith("/etc/skeleton/credstore.encrypted/")
    assert len({line.partition(":")[0] for line in bindings}) == 4
    assert not any("runner" in line for line in bindings)


def test_installer_fails_closed_and_does_not_activate_service():
    body = INSTALLER.read_text(encoding="utf-8")
    assert 'git ls-files -z "$pkg/*.py"' in body
    assert 'install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$STATE_ROOT"' in body
    assert 'install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$SCHEDULER_ROOT"' in body
    assert "systemctl disable skeleton-mail-operations.timer" in body
    assert "systemctl enable" not in body
    assert "systemctl start" not in body
    # Bootstrap is installed as source only, not executed or given any references.
    assert ('install -m 0750 -o root -g root "$SOURCE_ROOT/scripts/mail_reference_index_bootstrap.py"' in body)
    assert ' "$INSTALL_ROOT/mail_reference_index_bootstrap.py"' in body
    assert "mail_reference_index_bootstrap.py <" not in body
    assert "systemd-creds encrypt" not in body
    assert "skeleton-secret-reference-index.cred" not in body
