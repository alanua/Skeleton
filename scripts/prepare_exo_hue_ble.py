#!/usr/bin/env python3
"""Print a review-only EXO Hue BLE ActionPlan; never touches runtime state."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.home_edge.exo_hue_ble import build_review_plan, load_contract  # noqa: E402


DEFAULT_CONTRACT = REPO_ROOT / "config/home_edge/exo_hue_ble_plan.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--approval-reference", required=True)
    parser.add_argument("--artifact-sha256", required=True)
    args = parser.parse_args()
    plan = build_review_plan(
        load_contract(args.contract),
        request_id=args.request_id,
        approval_reference=args.approval_reference,
        artifact_sha256=args.artifact_sha256,
    )
    print(json.dumps(plan, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
