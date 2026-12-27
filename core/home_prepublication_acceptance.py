"""Fail-closed Home APK/backend pre-publication acceptance gate.

This module consumes sanitized evidence produced by the existing release path.  It
does not build, publish, install, or inspect an APK and never grants authority.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


SCHEMA = "skeleton.home.prepublication_acceptance.v1"
REPORT_SCHEMA = "skeleton.home.prepublication_report.v1"
REQUIRED_TOOLS = ("git", "diffoscope", "jadx", "androguard", "rea")
REQUIRED_LEDGER = tuple(f"R{i:02d}" for i in range(1, 29)) + ("U01",)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class InvalidEvidence(ValueError):
    pass


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise InvalidEvidence(code)


def _sha(value: Any, code: str) -> str:
    _require(isinstance(value, str) and SHA256_RE.fullmatch(value) is not None, code)
    return value


def _object(value: Any, fields: set[str], code: str) -> dict[str, Any]:
    _require(isinstance(value, dict) and set(value) == fields, code)
    return value


def _artifact(value: Any, *, baseline: bool) -> dict[str, Any]:
    fields = {"version_name", "version_code", "apk_sha256", "backend_sha256", "source_snapshot_sha256"}
    if baseline:
        fields |= {"stable_release", "release_record_sha256"}
    result = _object(value, fields, "artifact_fields")
    _require(isinstance(result["version_name"], str) and re.fullmatch(r"\d+\.\d+\.\d+", result["version_name"]) is not None, "version_name")
    _require(type(result["version_code"]) is int and result["version_code"] > 0, "version_code")
    for key in ("apk_sha256", "backend_sha256", "source_snapshot_sha256"):
        _sha(result[key], f"{key}_invalid")
    if baseline:
        _require(result["stable_release"] is True, "baseline_not_verified_stable")
        _sha(result["release_record_sha256"], "baseline_release_record_invalid")
    return result


def _entries(value: Any, key: str, code: str) -> dict[str, dict[str, Any]]:
    _require(isinstance(value, list) and 0 < len(value) <= 100, code)
    indexed: dict[str, dict[str, Any]] = {}
    for entry in value:
        _require(isinstance(entry, dict) and isinstance(entry.get(key), str), code)
        _require(entry[key] not in indexed, f"duplicate_{key}")
        indexed[entry[key]] = entry
    return indexed


def evaluate(evidence: Any) -> dict[str, Any]:
    blockers: list[str] = []
    try:
        document = _object(evidence, {
            "schema", "baseline", "candidate", "distributed", "comparisons",
            "regressions", "device_evidence", "tests", "operator_approval",
        }, "document_fields")
        _require(document["schema"] == SCHEMA, "schema")
        baseline = _artifact(document["baseline"], baseline=True)
        candidate = _artifact(document["candidate"], baseline=False)
        distributed = _object(document["distributed"], {"apk_sha256", "backend_sha256"}, "distributed_fields")
        _sha(distributed["apk_sha256"], "distributed_apk_invalid")
        _sha(distributed["backend_sha256"], "distributed_backend_invalid")
        comparisons = _entries(document["comparisons"], "tool", "comparisons_required")
        regressions = _entries(document["regressions"], "id", "regressions_required")
        tests = _entries(document["tests"], "id", "tests_required")
        device = _object(document["device_evidence"], {"result", "report_sha256", "apk_sha256", "backend_sha256"}, "device_evidence_fields")
        _sha(device["report_sha256"], "device_report_invalid")
        _sha(device["apk_sha256"], "device_apk_invalid")
        _sha(device["backend_sha256"], "device_backend_invalid")
        _require(document["operator_approval"] in {"pending", "approved"}, "operator_approval_state")
    except InvalidEvidence as exc:
        return _report("INVALID", [str(exc)])

    if candidate["version_code"] <= baseline["version_code"]:
        blockers.append("candidate_version_not_newer")
    for key in ("apk_sha256", "backend_sha256"):
        if distributed[key] != candidate[key]:
            blockers.append(f"distributed_{key.removesuffix('_sha256')}_mismatch")

    for tool in REQUIRED_TOOLS:
        item = comparisons.get(tool)
        if item is None:
            blockers.append(f"comparison_missing:{tool}")
            continue
        if set(item) != {"tool", "result", "report_sha256", "baseline_apk_sha256", "baseline_backend_sha256", "candidate_apk_sha256", "candidate_backend_sha256", "unexpected_changes"}:
            blockers.append(f"comparison_fields:{tool}")
            continue
        try:
            _sha(item["report_sha256"], "report")
        except InvalidEvidence:
            blockers.append(f"comparison_report_invalid:{tool}")
        if item["result"] != "pass":
            blockers.append(f"comparison_failed:{tool}")
        if item["baseline_apk_sha256"] != baseline["apk_sha256"] or item["candidate_apk_sha256"] != candidate["apk_sha256"]:
            blockers.append(f"comparison_artifact_mismatch:{tool}")
        if item["baseline_backend_sha256"] != baseline["backend_sha256"]:
            blockers.append(f"comparison_baseline_backend_mismatch:{tool}")
        if item["candidate_backend_sha256"] != candidate["backend_sha256"]:
            blockers.append(f"comparison_backend_mismatch:{tool}")
        if not isinstance(item["unexpected_changes"], list) or item["unexpected_changes"]:
            blockers.append(f"unexpected_changes:{tool}")

    for check_id in REQUIRED_LEDGER:
        item = regressions.get(check_id)
        if item is None:
            blockers.append(f"regression_missing:{check_id}")
            continue
        if set(item) != {"id", "result", "evidence_sha256", "apk_sha256", "backend_sha256"}:
            blockers.append(f"regression_fields:{check_id}")
            continue
        if item["result"] != "pass":
            blockers.append(f"regression_failed:{check_id}")
        try:
            _sha(item["evidence_sha256"], "evidence")
        except InvalidEvidence:
            blockers.append(f"regression_evidence_invalid:{check_id}")
        if item["apk_sha256"] != candidate["apk_sha256"] or item["backend_sha256"] != candidate["backend_sha256"]:
            blockers.append(f"regression_artifact_mismatch:{check_id}")
    for check_id in regressions.keys() - set(REQUIRED_LEDGER):
        blockers.append(f"unknown_regression:{check_id}")

    if device["result"] != "pass":
        blockers.append("device_evidence_failed")
    if device["apk_sha256"] != candidate["apk_sha256"] or device["backend_sha256"] != candidate["backend_sha256"]:
        blockers.append("device_evidence_artifact_mismatch")
    for test_id, item in tests.items():
        if set(item) != {"id", "result", "report_sha256", "apk_sha256", "backend_sha256"}:
            blockers.append(f"test_fields:{test_id}")
            continue
        if item["result"] != "pass":
            blockers.append(f"test_failed:{test_id}")
        try:
            _sha(item["report_sha256"], "report")
        except InvalidEvidence:
            blockers.append(f"test_report_invalid:{test_id}")
        if item["apk_sha256"] != candidate["apk_sha256"] or item["backend_sha256"] != candidate["backend_sha256"]:
            blockers.append(f"test_artifact_mismatch:{test_id}")

    return _report("BLOCKED" if blockers else "ACCEPTED_FOR_OPERATOR_REVIEW", blockers, candidate)


def _report(status: str, blockers: list[str], candidate: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "schema": REPORT_SCHEMA,
        "status": status,
        "ota_gate": "pass" if status == "ACCEPTED_FOR_OPERATOR_REVIEW" else "reject",
        "authorization": "none",
        "operator_approval_required": True,
        "candidate_apk_sha256": candidate["apk_sha256"] if candidate else None,
        "candidate_backend_sha256": candidate["backend_sha256"] if candidate else None,
        "blockers": sorted(set(blockers)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        raw = args.evidence.read_text(encoding="utf-8")
        _require(len(raw.encode()) <= 2_000_000, "evidence_too_large")
        evidence = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
        report = evaluate(evidence)
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        code = str(exc) if isinstance(exc, InvalidEvidence) else "evidence_unreadable_or_invalid"
        report = _report("INVALID", [code])
    output = json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n"
    if args.report:
        args.report.write_text(output, encoding="utf-8")
    print(output, end="")
    return 0 if report["status"] == "ACCEPTED_FOR_OPERATOR_REVIEW" else 2


def _reject_duplicate_keys(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        _require(key not in result, "duplicate_json_key")
        result[key] = value
    return result


if __name__ == "__main__":
    raise SystemExit(main())
