import json
import subprocess
import sys
from pathlib import Path

import pytest

from core.home_edge.exo_hue_ble import PlanError, build_review_plan, load_contract


ROOT = Path(__file__).parents[1]
CONTRACT = ROOT / "config/home_edge/exo_hue_ble_plan.json"
REQUEST_ID = "issue-5061-rollout-01"
APPROVAL = f"Skeleton_Home_Edge.root:{REQUEST_ID}"
DIGEST = "a" * 64


def test_plan_is_review_only_and_request_bound():
    plan = build_review_plan(
        load_contract(CONTRACT),
        request_id=REQUEST_ID,
        approval_reference=APPROVAL,
        artifact_sha256=DIGEST,
    )
    assert plan["status"] == "REVIEW"
    assert plan["approval_reference"] == APPROVAL
    assert plan["phases"][1]["inputs"]["artifact_sha256"] == DIGEST
    assert plan["phases"][1]["requirements"][-1].endswith("do not pair or contact the lamp")
    assert plan["receipt"]["final_status_until_physical_verification"] == "REVIEW"
    assert len(plan["plan_sha256"]) == 64


@pytest.mark.parametrize(
    ("approval", "digest"),
    [("approved", DIGEST), ("Skeleton_Home_Edge.root:other-request", DIGEST), (APPROVAL, "latest")],
)
def test_plan_rejects_unbound_approval_or_unpinned_artifact(approval, digest):
    with pytest.raises(PlanError):
        build_review_plan(
            load_contract(CONTRACT),
            request_id=REQUEST_ID,
            approval_reference=approval,
            artifact_sha256=digest,
        )


def test_cli_only_prints_json_plan(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "scripts/prepare_exo_hue_ble.py",
            "--request-id", REQUEST_ID,
            "--approval-reference", APPROVAL,
            "--artifact-sha256", DIGEST,
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    plan = json.loads(result.stdout)
    assert plan["target"] == "home-edge-01"
    assert list(tmp_path.iterdir()) == []
