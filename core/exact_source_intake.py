from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
from typing import Any, Mapping


MANIFEST_SCHEMA = "skeleton.exact_private_source_intake.v1"
RELEASE_RECEIPT_SCHEMA = "skeleton.exact_private_source_release_receipt.v1"
PUBLIC_RECEIPT_SCHEMA = "skeleton.exact_private_source_intake.public_receipt.v1"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_SECRET_KEY = re.compile(r"(?i)(secret|password|credential|private[_-]?key|api[_-]?key|token)")
_SECRET_VALUE = re.compile(
    r"(?i)(-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:sk|gh[opasu]|xox[baprs])[-_][A-Za-z0-9_-]{8,}|"
    r"(?:password|passwd|secret|token)\s*[:=]\s*\S+)"
)
_SECRET_PATH = re.compile(r"(?i)(^|/)(\.env(?:\.|$)|id_rsa|id_ed25519|[^/]*\.(?:pem|key)|secrets?)(/|$)")


class SourceIntakeError(ValueError):
    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class VerifiedSourceIntake:
    private_root: Path
    source_root: Path
    allowed_files: tuple[Path, ...]
    public_receipt: Mapping[str, object]


def verify_exact_source_intake(private_root: Path | str) -> VerifiedSourceIntake:
    """Verify an operator-staged private snapshot without copying or executing it."""
    root = Path(private_root)
    if not root.is_absolute():
        raise SourceIntakeError("PRIVATE_ROOT_NOT_ABSOLUTE")
    _require_safe_directory(root, "PRIVATE_ROOT_UNSAFE")
    manifest = _read_json(root, "intake-manifest.json", "MANIFEST")
    _reject_secret_material(manifest)
    _require_exact_keys(
        manifest,
        {
            "schema", "snapshot_id", "approval_ref", "release_version", "source_root",
            "source_tree_sha256", "release_receipt", "release_receipt_sha256",
            "allowed_files", "privacy_boundary", "deployment_authorized",
        },
        "MANIFEST",
    )
    if manifest["schema"] != MANIFEST_SCHEMA:
        raise SourceIntakeError("MANIFEST_SCHEMA_INVALID")
    _safe_id(manifest["snapshot_id"], "SNAPSHOT_ID_INVALID")
    _safe_id(manifest["approval_ref"], "APPROVAL_REF_INVALID")
    _safe_id(manifest["release_version"], "RELEASE_VERSION_INVALID")
    _sha(manifest["source_tree_sha256"], "SOURCE_TREE_HASH_INVALID")
    _sha(manifest["release_receipt_sha256"], "RELEASE_RECEIPT_HASH_INVALID")
    if manifest["source_root"] != "source" or manifest["release_receipt"] != "release-receipt.json":
        raise SourceIntakeError("INTAKE_PATH_NOT_FIXED")
    if manifest["privacy_boundary"] != "private_source_public_receipt_only":
        raise SourceIntakeError("PRIVACY_BOUNDARY_INVALID")
    if manifest["deployment_authorized"] is not False:
        raise SourceIntakeError("DEPLOYMENT_AUTHORITY_FORBIDDEN")

    receipt_bytes = _read_regular_file(root, "release-receipt.json", "RELEASE_RECEIPT")
    if _digest(receipt_bytes) != manifest["release_receipt_sha256"]:
        raise SourceIntakeError("RELEASE_RECEIPT_HASH_MISMATCH")
    try:
        receipt = json.loads(receipt_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SourceIntakeError("RELEASE_RECEIPT_JSON_INVALID") from None
    if not isinstance(receipt, dict):
        raise SourceIntakeError("RELEASE_RECEIPT_JSON_INVALID")
    _reject_secret_material(receipt)
    _require_exact_keys(
        receipt,
        {
            "schema", "receipt_id", "snapshot_id", "approval_ref", "release_version",
            "source_tree_sha256", "source_status", "deployment_status",
        },
        "RELEASE_RECEIPT",
    )
    if receipt["schema"] != RELEASE_RECEIPT_SCHEMA:
        raise SourceIntakeError("RELEASE_RECEIPT_SCHEMA_INVALID")
    _safe_id(receipt["receipt_id"], "RECEIPT_ID_INVALID")
    for key in ("snapshot_id", "approval_ref", "release_version", "source_tree_sha256"):
        if receipt[key] != manifest[key]:
            raise SourceIntakeError("RELEASE_RECEIPT_BINDING_MISMATCH")
    if receipt["source_status"] != "approved_exact_snapshot":
        raise SourceIntakeError("SOURCE_NOT_APPROVED")
    if receipt["deployment_status"] != "not_deployed":
        raise SourceIntakeError("DEPLOYMENT_STATUS_INVALID")

    entries = manifest["allowed_files"]
    if not isinstance(entries, list) or not entries or len(entries) > 512:
        raise SourceIntakeError("ALLOWLIST_INVALID")
    source_root = root / "source"
    _require_safe_directory(source_root, "SOURCE_ROOT_UNSAFE")
    normalized: list[tuple[str, str]] = []
    paths: list[Path] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"path", "sha256"}:
            raise SourceIntakeError("ALLOWLIST_ENTRY_INVALID")
        relative = _safe_relative_path(entry["path"])
        expected = _sha(entry["sha256"], "SOURCE_FILE_HASH_INVALID")
        if relative in seen:
            raise SourceIntakeError("ALLOWLIST_DUPLICATE_PATH")
        seen.add(relative)
        data = _read_regular_file(source_root, relative, "SOURCE_FILE")
        if _digest(data) != expected:
            raise SourceIntakeError("SOURCE_FILE_HASH_MISMATCH")
        normalized.append((relative, expected))
        paths.append(source_root / relative)
    tree_hash = _tree_digest(normalized)
    if tree_hash != manifest["source_tree_sha256"]:
        raise SourceIntakeError("SOURCE_TREE_HASH_MISMATCH")

    public = {
        "schema": PUBLIC_RECEIPT_SCHEMA,
        "status": "verified",
        "snapshot_id": manifest["snapshot_id"],
        "approval_ref": manifest["approval_ref"],
        "release_version": manifest["release_version"],
        "release_receipt_id": receipt["receipt_id"],
        "source_tree_sha256": tree_hash,
        "verified_file_count": len(paths),
        "privacy_boundary": "private_source_public_receipt_only",
        "deployment_status": "not_deployed",
    }
    return VerifiedSourceIntake(root, source_root, tuple(paths), public)


def source_tree_sha256(entries: Mapping[str, str]) -> str:
    """Build the canonical tree hash used by manifests and operator tooling."""
    normalized = [(_safe_relative_path(path), _sha(value, "SOURCE_FILE_HASH_INVALID")) for path, value in entries.items()]
    if not normalized:
        raise SourceIntakeError("ALLOWLIST_INVALID")
    return _tree_digest(normalized)


def _read_json(root: Path, relative: str, label: str) -> dict[str, Any]:
    data = _read_regular_file(root, relative, label)
    try:
        value = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SourceIntakeError(f"{label}_JSON_INVALID") from None
    if not isinstance(value, dict):
        raise SourceIntakeError(f"{label}_JSON_INVALID")
    return value


def _read_regular_file(root: Path, relative: str, label: str) -> bytes:
    path = root
    for part in PurePosixPath(relative).parts:
        path = path / part
        try:
            item = os.lstat(path)
        except OSError:
            raise SourceIntakeError(f"{label}_MISSING") from None
        if stat.S_ISLNK(item.st_mode):
            raise SourceIntakeError(f"{label}_PATH_UNSAFE")
    if not stat.S_ISREG(item.st_mode):
        raise SourceIntakeError(f"{label}_NOT_REGULAR")
    try:
        return path.read_bytes()
    except OSError:
        raise SourceIntakeError(f"{label}_READ_FAILED") from None


def _require_safe_directory(path: Path, reason: str) -> None:
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        try:
            item = os.lstat(current)
        except OSError:
            raise SourceIntakeError(reason) from None
        if stat.S_ISLNK(item.st_mode) or not stat.S_ISDIR(item.st_mode):
            raise SourceIntakeError(reason)


def _safe_relative_path(value: object) -> str:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise SourceIntakeError("SOURCE_PATH_UNSAFE")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise SourceIntakeError("SOURCE_PATH_UNSAFE")
    normalized = path.as_posix()
    if _SECRET_PATH.search(normalized):
        raise SourceIntakeError("SECRET_PATH_REJECTED")
    return normalized


def _reject_secret_material(value: object) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str) or _SECRET_KEY.search(key):
                raise SourceIntakeError("SECRET_MATERIAL_REJECTED")
            _reject_secret_material(child)
    elif isinstance(value, list):
        for child in value:
            _reject_secret_material(child)
    elif isinstance(value, str) and _SECRET_VALUE.search(value):
        raise SourceIntakeError("SECRET_MATERIAL_REJECTED")


def _require_exact_keys(value: Mapping[str, object], keys: set[str], label: str) -> None:
    if set(value) != keys:
        raise SourceIntakeError(f"{label}_FIELDS_INVALID")


def _safe_id(value: object, reason: str) -> str:
    if not isinstance(value, str) or _SAFE_ID.fullmatch(value) is None:
        raise SourceIntakeError(reason)
    return value


def _sha(value: object, reason: str) -> str:
    if not isinstance(value, str) or _HEX64.fullmatch(value) is None:
        raise SourceIntakeError(reason)
    return value


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _tree_digest(entries: list[tuple[str, str]]) -> str:
    canonical = "".join(f"{path}\0{digest}\n" for path, digest in sorted(entries))
    return _digest(canonical.encode("utf-8"))
