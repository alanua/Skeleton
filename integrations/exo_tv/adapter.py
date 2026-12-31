"""Private-install bindings for Media #108. No external imports or I/O at import."""
from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import threading

from core.home_edge.executor_gateway import execute_home_edge_request

OPERATION = {
    "operation_id": "exo_tv_media_execute_v1",
    "execution_node": "home-edge-01",
    "argv": ["/usr/local/libexec/skeleton-exo-tv-worker"],
    "execution_lane": "routine_mutation",
    "run_as": "desktop-user",
    "timeout_seconds": 15,
    "approval_gate": "operator_approval_required",
}
MAX_BODY = 8192


class Rejected(ValueError):
    pass


def command(value):
    if not isinstance(value, dict) or set(value) - {
        "action", "media_context", "request_id", "position_seconds"
    }:
        raise Rejected("invalid command")
    action = value.get("action")
    context, request_id = value.get("media_context"), value.get("request_id")
    if action not in ("playpause", "back", "forward", "seek"):
        raise Rejected("invalid action")
    if not isinstance(context, str) or not 1 <= len(context) <= 4096:
        raise Rejected("invalid context")
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,96}", request_id):
        raise Rejected("invalid request")
    result = dict(action=action, media_context=context, request_id=request_id)
    if action == "seek":
        position = value.get("position_seconds")
        if type(position) not in (int, float) or not math.isfinite(position) or not 0 <= position <= 604800:
            raise Rejected("invalid position")
        result["position_seconds"] = position
    elif "position_seconds" in value:
        raise Rejected("unexpected position")
    if len(json.dumps(result).encode()) > MAX_BODY:
        raise Rejected("command too large")
    return result


def worker(raw, execute):
    """Registered worker binding: execute is the exact externally supplied Media execute()."""
    try:
        if not isinstance(raw, bytes) or len(raw) > MAX_BODY:
            raise Rejected("invalid input")
        data = command(json.loads(raw))
    except (ValueError, TypeError, UnicodeError):
        return {"status": "rejected"}
    try:
        result = execute(**data)
        status = result.get("status") if isinstance(result, dict) else None
        return {"status": status if status in ("sent", "rejected", "uncertain") else "uncertain"}
    except Exception:
        return {"status": "uncertain"}


class Dispatch:
    def __init__(self, read_operation, approval, write_receipt=None, gateway=execute_home_edge_request):
        self.read_operation = read_operation
        self.approval = approval
        self.write_receipt = write_receipt
        self.gateway = gateway

    def __call__(self, **payload):
        try:
            data = command(payload)
            if self.read_operation(OPERATION["operation_id"]) != OPERATION:
                raise Rejected("registry drift")
            approval = self.approval(data["request_id"])
            if not isinstance(approval, str) or not approval.strip():
                raise Rejected("approval required")
        except Exception:
            return {"status": "rejected"}
        status = "uncertain"
        try:
            receipt = self.gateway({
                "request_id": data["request_id"], "node_id": OPERATION["execution_node"],
                "execution_lane": OPERATION["execution_lane"], "argv": list(OPERATION["argv"]),
                "run_as": OPERATION["run_as"], "mode": "argv",
                "timeout_seconds": OPERATION["timeout_seconds"],
                "operator_approval_ref": approval,
                "idempotency_key": "exo-tv:" + data["request_id"],
                "stdin_text": json.dumps(data, separators=(",", ":")),
                "max_output_bytes": 1024, "public": False,
            })
            # stdout is parsed locally and never returned, logged, or persisted.
            if (receipt.status == "ok" and receipt.node_id == OPERATION["execution_node"]
                    and receipt.request_id == data["request_id"] and receipt.exit_code == 0):
                output = json.loads(receipt.stdout) if len(receipt.stdout.encode()) <= 1024 else None
                if isinstance(output, dict) and set(output) == {"status"} and output["status"] in ("sent", "rejected", "uncertain"):
                    status = output["status"]
        except Exception:
            pass
        result = {"status": status}
        if self.write_receipt is not None:
            try:
                self.write_receipt({"operation_id": OPERATION["operation_id"], "request_id": data["request_id"], **result})
            except Exception:
                return {"status": "uncertain"}
        return result


class PanelAdapter:
    """Host calls only AFTER ha_session/origin/CSRF checks. One instance per process.

    make_remote is a private binding to the exact PR #108 constructor. snapshot and
    mutate are private wrappers around its actual signatures; no guessed Media API.
    """
    def __init__(self, make_remote, player_id, dispatch, snapshot, mutate):
        if not isinstance(player_id, str) or not player_id.strip():
            raise Rejected("registered player required")
        self.remote = make_remote(host="127.0.0.1", port=8100, music_player_id=player_id,
                                  context_secret=secrets.token_bytes(32), dispatch=dispatch)
        self.snapshot, self.operation = snapshot, mutate
        self.lock = threading.Lock()
        self.seen = set()

    @staticmethod
    def credentials(digest, csrf):
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest) or not isinstance(csrf, str) or not csrf:
            raise Rejected("session required")

    def state(self, digest, csrf):
        self.credentials(digest, csrf)
        with self.lock:
            return self.snapshot(self.remote, digest, csrf)

    def mutate(self, digest, csrf, body):
        self.credentials(digest, csrf)
        data = command(body)
        with self.lock:
            key = (digest, data["request_id"])
            if key in self.seen or len(self.seen) >= 100000:
                raise Rejected("duplicate or capacity")
            self.seen.add(key)  # includes uncertain attempts; never retry a toggle
            return self.operation(self.remote, digest, csrf, **data)
