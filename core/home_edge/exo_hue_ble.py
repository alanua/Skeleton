"""Review-only preparation for the EXO Hue BLE Home Edge integration.

This module deliberately creates data, not side effects.  A later, separately
approved Home Edge request may translate the steps into signed executor calls.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


SCHEMA = "skeleton.home_edge.exo_hue_ble_plan.v1"
RECEIPT_SCHEMA = "skeleton.home_edge.exo_hue_ble_receipt.v1"
APPROVAL_PREFIX = "Skeleton_Home_Edge.root:"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{7,127}$")


class PlanError(ValueError):
    """The preparation input is not safe enough to form an ActionPlan."""


def load_contract(path: Path) -> dict[str, Any]:
    contract = json.loads(path.read_text(encoding="utf-8"))
    if contract.get("schema") != SCHEMA or contract.get("status") != "REVIEW":
        raise PlanError("contract must use the v1 schema and remain REVIEW")
    if contract.get("controls", {}).get("runtime_deploy_allowed") is not False:
        raise PlanError("preparation contract must prohibit runtime deployment")
    if contract.get("controls", {}).get("secret_material_allowed") is not False:
        raise PlanError("preparation contract must prohibit secret material")
    return contract


def _validate_request(request_id: str, approval_reference: str, artifact_sha256: str) -> None:
    if not REQUEST_ID_RE.fullmatch(request_id):
        raise PlanError("request_id must be an opaque 8-128 character identifier")
    expected = f"{APPROVAL_PREFIX}{request_id}"
    if approval_reference != expected:
        raise PlanError("approval must be request-bound Skeleton_Home_Edge.root approval")
    if not SHA256_RE.fullmatch(artifact_sha256):
        raise PlanError("artifact_sha256 must be a lowercase SHA-256 digest")


def build_review_plan(
    contract: dict[str, Any],
    *,
    request_id: str,
    approval_reference: str,
    artifact_sha256: str,
) -> dict[str, Any]:
    """Return a deterministic, non-executing plan for operator review."""
    _validate_request(request_id, approval_reference, artifact_sha256)
    canonical_contract = json.dumps(contract, sort_keys=True, separators=(",", ":"))
    contract_sha256 = hashlib.sha256(canonical_contract.encode()).hexdigest()
    proxy = contract["proxy"]
    adapter = contract["adapter"]

    phases = [
        {
            "phase": "preflight_read_only",
            "lane": "read_only",
            "checks": [
                "Debian release is 13 and node identity is home-edge-01",
                "lsusb still reports exactly one 0a12:0001 controller as hci0",
                "bluetoothd is absent/inactive and no process owns the controller",
                "TCP 6053 is unused and reachable from HAOS VM100 only as intended",
                "staged artifact digest and version output match this plan",
                "capture baseline rfkill, HCI LE features, service state, and HA entries"
            ]
        },
        {
            "phase": "install_disabled",
            "lane": "privileged_mutation",
            "requires_exact_approval": approval_reference,
            "inputs": {
                "staged_asset": proxy["asset"],
                "artifact_sha256": artifact_sha256,
                "version": proxy["version"],
                "adapter": adapter["hci"]
            },
            "requirements": [
                "install only the hash-verified static binary and reviewed systemd unit",
                "create a root-readable 0600 Noise key without logging or argv exposure",
                "force kernel backend, hci0, one connection slot, active scan, update checks off",
                "leave the unit disabled and stopped; do not pair or contact the lamp"
            ]
        },
        {
            "phase": "gatt_canary",
            "lane": "privileged_mutation",
            "requires_new_approval": True,
            "requirements": [
                "start proxy only after a fresh state-bound approval",
                "verify encrypted ESPHome API and active-connection capability with a mock or disposable BLE peripheral",
                "do not use, reset, unpair, or write to the live Hue lamp"
            ]
        },
        {
            "phase": "physical_verification",
            "status": "REVIEW",
            "requires_new_approval": True,
            "requirements": [
                "operator confirms lamp model ID and intentionally enables Hue pairing mode",
                "operator completes the hue_ble config flow and on/off/brightness observations",
                "retain REVIEW until rollback and physical state are independently checked"
            ]
        }
    ]
    plan = {
        "schema": "skeleton.home_edge.action_plan.v1",
        "status": "REVIEW",
        "request_id": request_id,
        "approval_reference": approval_reference,
        "contract_sha256": contract_sha256,
        "target": contract["node_id"],
        "executor": contract["controls"]["executor"],
        "phases": phases,
        "rollback": [
            "stop and disable the proxy unit",
            "restore any replaced files from the request-scoped backup",
            "remove the HA ESPHome proxy entry and hue_ble entry created in this rollout",
            "remove request-created key and bond data only after receipt capture",
            "verify hci0 is released and baseline HA config entries are unchanged"
        ],
        "receipt": {
            "schema": RECEIPT_SCHEMA,
            "required_fields": [
                "request_id", "approval_reference", "plan_sha256", "artifact_sha256",
                "executor_receipt_hash", "pre_state", "post_state", "rollback_state",
                "operator_physical_verification", "final_status"
            ],
            "final_status_until_physical_verification": "REVIEW"
        }
    }
    plan["plan_sha256"] = hashlib.sha256(
        json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return plan
