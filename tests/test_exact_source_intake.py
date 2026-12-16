from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from core.exact_source_intake import (
    MANIFEST_SCHEMA,
    RELEASE_RECEIPT_SCHEMA,
    SourceIntakeError,
    source_tree_sha256,
    verify_exact_source_intake,
)


def _write_bundle(root: Path) -> tuple[dict[str, object], dict[str, object]]:
    source = root / "source" / "app"
    source.mkdir(parents=True, exist_ok=True)
    body = b"print('synthetic exact source')\n"
    (source / "main.py").write_bytes(body)
    file_hash = hashlib.sha256(body).hexdigest()
    tree_hash = source_tree_sha256({"app/main.py": file_hash})
    receipt: dict[str, object] = {
        "schema": RELEASE_RECEIPT_SCHEMA,
        "receipt_id": "release-receipt-100",
        "snapshot_id": "media-100-approved",
        "approval_ref": "issue-5117-operator-approval",
        "release_version": "1.4.58",
        "source_tree_sha256": tree_hash,
        "source_status": "approved_exact_snapshot",
        "deployment_status": "not_deployed",
    }
    receipt_bytes = json.dumps(receipt, sort_keys=True).encode()
    (root / "release-receipt.json").write_bytes(receipt_bytes)
    manifest: dict[str, object] = {
        "schema": MANIFEST_SCHEMA,
        "snapshot_id": receipt["snapshot_id"],
        "approval_ref": receipt["approval_ref"],
        "release_version": receipt["release_version"],
        "source_root": "source",
        "source_tree_sha256": tree_hash,
        "release_receipt": "release-receipt.json",
        "release_receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
        "allowed_files": [{"path": "app/main.py", "sha256": file_hash}],
        "privacy_boundary": "private_source_public_receipt_only",
        "deployment_authorized": False,
    }
    (root / "intake-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return manifest, receipt


def _rewrite(root: Path, name: str, value: dict[str, object]) -> None:
    (root / name).write_text(json.dumps(value, sort_keys=True), encoding="utf-8")


def _reason(root: Path) -> str:
    with pytest.raises(SourceIntakeError) as caught:
        verify_exact_source_intake(root)
    return caught.value.reason_code


def test_verified_bundle_returns_only_bounded_paths_and_public_safe_receipt(tmp_path: Path) -> None:
    _write_bundle(tmp_path)
    result = verify_exact_source_intake(tmp_path)

    assert result.allowed_files == (tmp_path / "source/app/main.py",)
    assert result.public_receipt["status"] == "verified"
    assert result.public_receipt["verified_file_count"] == 1
    assert result.public_receipt["deployment_status"] == "not_deployed"
    rendered = json.dumps(result.public_receipt)
    assert str(tmp_path) not in rendered
    assert "synthetic exact source" not in rendered


def test_synthetic_source_hash_mismatch_fails_closed(tmp_path: Path) -> None:
    _write_bundle(tmp_path)
    (tmp_path / "source/app/main.py").write_text("changed", encoding="utf-8")
    assert _reason(tmp_path) == "SOURCE_FILE_HASH_MISMATCH"


def test_missing_release_receipt_fails_closed(tmp_path: Path) -> None:
    _write_bundle(tmp_path)
    (tmp_path / "release-receipt.json").unlink()
    assert _reason(tmp_path) == "RELEASE_RECEIPT_MISSING"


@pytest.mark.parametrize("path", ["../escape.py", "/tmp/escape.py", "app/../../escape.py", "app\\main.py"])
def test_path_escape_is_rejected(tmp_path: Path, path: str) -> None:
    manifest, _ = _write_bundle(tmp_path)
    manifest["allowed_files"] = [{"path": path, "sha256": "a" * 64}]
    _rewrite(tmp_path, "intake-manifest.json", manifest)
    assert _reason(tmp_path) == "SOURCE_PATH_UNSAFE"


def test_secret_control_value_and_secret_path_are_rejected(tmp_path: Path) -> None:
    manifest, _ = _write_bundle(tmp_path)
    manifest["approval_ref"] = "token=synthetic-sensitive-value"
    _rewrite(tmp_path, "intake-manifest.json", manifest)
    assert _reason(tmp_path) == "SECRET_MATERIAL_REJECTED"

    manifest, _ = _write_bundle(tmp_path)
    manifest["allowed_files"] = [{"path": ".env", "sha256": "a" * 64}]
    _rewrite(tmp_path, "intake-manifest.json", manifest)
    assert _reason(tmp_path) == "SECRET_PATH_REJECTED"


def test_receipt_binding_mismatch_and_deployment_authority_are_rejected(tmp_path: Path) -> None:
    manifest, receipt = _write_bundle(tmp_path)
    receipt["release_version"] = "stale-version"
    receipt_bytes = json.dumps(receipt, sort_keys=True).encode()
    (tmp_path / "release-receipt.json").write_bytes(receipt_bytes)
    manifest["release_receipt_sha256"] = hashlib.sha256(receipt_bytes).hexdigest()
    _rewrite(tmp_path, "intake-manifest.json", manifest)
    assert _reason(tmp_path) == "RELEASE_RECEIPT_BINDING_MISMATCH"

    manifest, _ = _write_bundle(tmp_path)
    manifest["deployment_authorized"] = True
    _rewrite(tmp_path, "intake-manifest.json", manifest)
    assert _reason(tmp_path) == "DEPLOYMENT_AUTHORITY_FORBIDDEN"


def test_symlinked_allowlisted_source_is_rejected(tmp_path: Path) -> None:
    _write_bundle(tmp_path)
    target = tmp_path / "outside.py"
    target.write_text("outside", encoding="utf-8")
    source = tmp_path / "source/app/main.py"
    source.unlink()
    source.symlink_to(target)
    assert _reason(tmp_path) == "SOURCE_FILE_PATH_UNSAFE"
