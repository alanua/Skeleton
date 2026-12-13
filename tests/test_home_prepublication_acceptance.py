from __future__ import annotations

import json

from core.home_prepublication_acceptance import REQUIRED_LEDGER, evaluate, main


A = "a" * 64
B = "b" * 64
C = "c" * 64
D = "d" * 64
E = "e" * 64


def evidence() -> dict:
    artifact = {"apk_sha256": B, "backend_sha256": C}
    return {
        "schema": "skeleton.home.prepublication_acceptance.v1",
        "baseline": {
            "version_name": "1.4.57", "version_code": 173,
            "apk_sha256": A, "backend_sha256": D, "source_snapshot_sha256": D,
            "stable_release": True, "release_record_sha256": E,
        },
        "candidate": {
            "version_name": "1.4.58", "version_code": 174,
            **artifact, "source_snapshot_sha256": E,
        },
        "distributed": artifact.copy(),
        "comparisons": [
            {"tool": tool, "result": "pass", "report_sha256": E,
             "baseline_apk_sha256": A, "candidate_apk_sha256": B,
             "baseline_backend_sha256": D,
             "candidate_backend_sha256": C, "unexpected_changes": []}
            for tool in ("git", "diffoscope", "jadx", "androguard", "rea")
        ],
        "regressions": [
            {"id": check_id, "result": "pass", "evidence_sha256": E,
             "apk_sha256": B, "backend_sha256": C}
            for check_id in REQUIRED_LEDGER
        ],
        "device_evidence": {"result": "pass", "report_sha256": E, **artifact},
        "tests": [{"id": "home-release-suite", "result": "pass", "report_sha256": E, **artifact}],
        "operator_approval": "pending",
    }


def test_complete_evidence_only_opens_operator_review() -> None:
    report = evaluate(evidence())
    assert report["status"] == "ACCEPTED_FOR_OPERATOR_REVIEW"
    assert report["ota_gate"] == "pass"
    assert report["authorization"] == "none"
    assert report["operator_approval_required"] is True


def test_missing_evidence_fails_closed() -> None:
    value = evidence()
    value["comparisons"] = [x for x in value["comparisons"] if x["tool"] != "diffoscope"]
    value["regressions"] = [x for x in value["regressions"] if x["id"] != "R18"]
    report = evaluate(value)
    assert report["ota_gate"] == "reject"
    assert "comparison_missing:diffoscope" in report["blockers"]
    assert "regression_missing:R18" in report["blockers"]


def test_unexpected_change_rejects_release() -> None:
    value = evidence()
    value["comparisons"][0]["unexpected_changes"] = ["unreviewed-permission"]
    assert "unexpected_changes:git" in evaluate(value)["blockers"]


def test_failed_test_and_device_evidence_reject_release() -> None:
    value = evidence()
    value["tests"][0]["result"] = "fail"
    value["device_evidence"]["result"] = "unverified"
    blockers = evaluate(value)["blockers"]
    assert "test_failed:home-release-suite" in blockers
    assert "device_evidence_failed" in blockers


def test_unverified_baseline_rejects_input() -> None:
    value = evidence()
    value["baseline"]["stable_release"] = False
    assert evaluate(value)["blockers"] == ["baseline_not_verified_stable"]


def test_distributed_backend_must_equal_reviewed_backend() -> None:
    value = evidence()
    value["distributed"]["backend_sha256"] = D
    assert "distributed_backend_mismatch" in evaluate(value)["blockers"]


def test_stale_regression_and_device_evidence_rejects_release() -> None:
    value = evidence()
    value["regressions"][0]["apk_sha256"] = A
    value["device_evidence"]["backend_sha256"] = D
    blockers = evaluate(value)["blockers"]
    assert "regression_artifact_mismatch:R01" in blockers
    assert "device_evidence_artifact_mismatch" in blockers


def test_cli_writes_machine_readable_report(tmp_path, monkeypatch, capsys) -> None:
    source = tmp_path / "evidence.json"
    report_path = tmp_path / "report.json"
    source.write_text(json.dumps(evidence()), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["gate", str(source), "--report", str(report_path)])
    assert main() == 0
    assert json.loads(capsys.readouterr().out) == json.loads(report_path.read_text())


def test_duplicate_json_key_is_invalid(tmp_path, monkeypatch, capsys) -> None:
    source = tmp_path / "evidence.json"
    source.write_text('{"schema":"x","schema":"y"}', encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["gate", str(source)])
    assert main() == 2
    assert json.loads(capsys.readouterr().out)["ota_gate"] == "reject"
