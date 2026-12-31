from __future__ import annotations

import argparse
import base64
import binascii
from collections.abc import Callable, Mapping
from contextvars import ContextVar
import csv
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
import shlex
import shutil
import sqlite3
import stat
import subprocess
import sys
import sysconfig
import socket
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODULE_ROOT = ROOT
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.audit_ledger import AuditLedger, validate_public_safe_payload
from core.aufmass_source_pack import validate_source_pack_manifest
from core.codex_runtime_recovery import (
    CodexRuntimeRecoveryError,
    pinned_codex_recovery_marker_present,
    pinned_codex_runtime_path,
)
from core.control_recovery import (
    CODEGEN_UNKNOWN_VARIANT_MAX_MESSAGE,
    CONTROL_RECOVERY_SCHEMA,
    FailureClass,
    RecoveryStore,
    derive_failure_fingerprint,
    execute_recovery_packet,
    is_codegen_unknown_variant_max_failure,
    production_control_recovery_db_path,
)
from core.hermes_private_memory import (
    orient_hermes_private_memory,
    record_hermes_private_memory_note,
    write_hermes_private_memory_heartbeat,
)
from core.home_edge.esp_lab_activation import (
    OPERATOR_APPROVAL_REF as HOME_EDGE_ESP_LAB_STAGE1_ACTIVATION_OPERATOR_APPROVAL,
    TASK_ID as HOME_EDGE_ESP_LAB_STAGE1_ACTIVATION_TASK_ID,
    activate_esp_lab_stage1,
)
from core.hermes_worker import run_hermes_memory_task_packet
from core.loop_controller import LoopPolicy
from core.loop_engine import LoopEngine
from core.loop_runner_adapter import run_loop_task_packet
from core.loop_state_store import LoopStateStore
from core.mail_gmail_production_canary import (
    GmailReadonlyCanaryError,
    MAIL_GMAIL_READONLY_CANARY_TASK_ID,
    allowed_gmail_canary_accounts,
    blocked_gmail_readonly_receipt,
    run_gmail_readonly_canary,
)
from core.runner_diagnostic_executor import (
    MEMPALACE_SYNTHETIC_BENCHMARK_SCHEMA,
    MEMPALACE_SYNTHETIC_BENCHMARK_TIMEOUT_SECONDS,
    MEMPALACE_SYNTHETIC_NAMESPACE,
    MEMPALACE_SYNTHETIC_PRIVATE_MARKERS,
    MEMPALACE_SYNTHETIC_PROJECT_ID,
    MEMPALACE_SYNTHETIC_REQUIRED_STABLE_REASONS,
    execute_mempalace_synthetic_runtime_smoke as _execute_mempalace_synthetic_runtime_smoke,
    mempalace_benchmark_output_has_private_marker as _executor_mempalace_benchmark_output_has_private_marker,
    parse_mempalace_benchmark_json as _executor_parse_mempalace_benchmark_json,
    reject_mempalace_runtime_smoke_issue_input as _executor_reject_mempalace_runtime_smoke_issue_input,
    validate_mempalace_benchmark_report as _executor_validate_mempalace_benchmark_report,
)
from core.runner_vnext_cutover_bridge import (
    VNEXT_MODE_AUTHORITATIVE,
    VNEXT_MODES,
    VNextCutoverBridgeError,
    evaluate_vnext_cutover_bridge,
)
from core.runner_vnext_authority import (
    ROUTE_CODE_GENERATION as VNEXT_ROUTE_CODE_GENERATION,
    RunnerVNextAuthorityError,
    RunnerVNextRuntimeConfig,
    authority_receipt_from_bound,
    bind_runner_operation,
    authoritative_route_inventory_proof,
    build_authoritative_stores,
    grant_green_authority,
    prepare_green_authority,
)
from core.runner_vnext_contracts import PrivacyClass
from core.runner_vnext_execution import GreenExecutionError, GreenExecutionLifecycle
from core.runner_vnext_live_codegen import (
    LiveCodegenAdapter,
    PollerMechanicalCodegenBackend,
    RunnerVNextLiveCodegenError,
)
from core.runner_vnext_leases import Lane
from core.runner_vnext_routing import NodeCapabilityRegistry, NodeCapabilitySnapshot
from core.runner_vnext_queue import (
    RunnerVNextQueueItem,
    RunnerVNextQueueSource,
    registered_runner_queue_sources,
    runner_vnext_queue_item_priority_key,
)
from core.runner_shadow_integration import (
    MAINTENANCE_TASK_KIND_BY_ID as SHADOW_MAINTENANCE_TASK_KIND_BY_ID,
    RunnerShadowReceipt,
    RunnerShadowCompatibilityBindings,
    ShadowBlocked,
    blocked_shadow_receipt,
    evaluate_shadow_from_normalized_metadata,
    gate_context_from_metadata,
    registry_parity_reason_codes,
    runner_task_from_normalized_metadata,
    task_envelope_hash,
)
from core.runner_executor import CallableRunnerExecutor, RunnerExecutorError
from core.runner_executor_registry import RunnerExecutorRegistry
from core.runner_gate import ROUTE_REQUIRED_CAPABILITIES, RunnerGate
from core.runner_repository_maintenance_executor import (
    BUILD_AND_LOCAL_OTA_OPERATION,
    HOME_EDGE_ESP_LAB_STAGE1_SIGNER_APPROVED_MAIN_SHA,
    HOME_EDGE_ESP_LAB_STAGE1_SIGNER_INSTALLER_BLOB,
    HOME_EDGE_ESP_LAB_STAGE1_SIGNER_INSTALL_TASK_ID,
    HOME_EDGE_ESP_LAB_STAGE1_SIGNER_OPERATOR_APPROVAL,
    LAVALAMP_APPROVAL_REFERENCE,
    LAVALAMP_ARTIFACT_ROOT,
    LAVALAMP_IDEMPOTENCY_KEY,
    LAVALAMP_PLATFORMIO_ENV,
    LAVALAMP_RELAY,
    LAVALAMP_REPOSITORY,
    LAVALAMP_REQUIRED_EFFECTS,
    LAVALAMP_SOURCE_BRANCH,
    LAVALAMP_SOURCE_SHA,
    LAVALAMP_TARGET,
    LAVALAMP_WLED_SHA,
    RepositoryMaintenanceExecutor,
    RegisteredMaintenanceExecutor,
    execute_home_edge_esp_lab_stage1_signer_install as _execute_home_edge_esp_lab_stage1_signer_install,
)
from core.runner_loop_control_executor import (
    LOOP_ENGINE_PACKET,
    LOOP_STATE_DB_ENV,
    execute_loop_engine_packet as _execute_loop_engine_packet,
    loop_receipt_report as _executor_loop_receipt_report,
    loop_receipt_status_line as _executor_loop_receipt_status_line,
    loop_state_db_path as _executor_loop_state_db_path,
    loop_task_packet_from_body as _executor_loop_task_packet_from_body,
)
from core.private_memory import healthcheck_private_memory, write_public_heartbeat
from core.runner_private_memory_source_inventory import (
    CANDIDATE_CATEGORIES as PRIVATE_MEMORY_INVENTORY_CATEGORIES,
    TASK_ID as PRIVATE_MEMORY_PHASE_A_INVENTORY,
    execute_private_memory_phase_a_inventory,
)
from core.runner_five_layer_memory_activation import (
    TASK_ID as ACTIVATE_FIVE_LAYER_PRIVATE_MEMORY,
    execute_five_layer_memory_activation,
)
from core.merge_policy_checker import (
    AUTO_MERGE_ALLOWED,
    DelegatedMergePolicyChecker,
)
from core.private_static_site_runtime import (
    DEPLOY_TASK_ID as DEPLOY_PRIVATE_STATIC_SITE,
    PRIVATE_KEY_MARKERS,
    PREPARE_TASK_ID as PREPARE_PRIVATE_STATIC_SITE_HANDOFF,
    deploy_private_static_site as _execute_deploy_private_static_site,
    prepare_private_static_site_handoff as _execute_prepare_private_static_site_handoff,
)
from core.project_tree import get_project, get_project_by_repo, load_project_tree
from core.runner_child_environment import (
    CODEX_AUTH_MODE_CHATGPT,
    CODEX_AUTH_MODE_OPENAI_API,
    prepare_primary_codex_environment,
    sanitize_codegen_child_environment,
    sanitize_validation_child_environment,
    selected_primary_codex_auth_mode,
)
from integrations.credential_runtime import RegisteredCredentialRuntimeError
from core.runner_process_observer import (
    build_spawn_trace_command,
    parse_first_denied_filesystem_event,
)
from core.secret_reference import (
    SecretReferenceRegistrationError,
    registered_bitwarden_reference_from_systemd_index,
)
from core.runner_codegen_router import (
    CodegenRouteError,
    codex_failure_allows_secondary,
    openhands_secondary_command,
    prepare_openhands_secondary_environment,
    select_openhands_secondary_route,
    task_contract_allows_cloud_secondary,
)
from core.runner_retry_policy import (
    ALLOW_FIRST_ATTEMPT,
    ALLOW_ONE_TIME_OVERRIDE,
    BLOCK_REPEATED_REASON,
    NEEDS_OPERATOR,
    PriorBlockedReport,
    ROUTE_CODE_GENERATION,
    ROUTE_PUBLISH_ONLY,
    ROUTE_RUNTIME_ONLY,
    RetryCondition,
    RetryDecision,
    append_retry_fields,
    evaluate_retry_policy,
    expected_output_validation,
    extract_retry_override,
    one_time_override_hash,
    parse_prior_blocked_reports,
)
from core.runner_task import RunnerTask as CoreRunnerTask
from core.scheduler_engine import SchedulerEngine, production_scheduler_db_path
from core.scheduler_models import ScheduleSpec, build_execution_proposal, stable_occurrence_id
from core.scheduler_store import SchedulerStore
from core.shared_dispatch import PRIVACY_PUBLIC_SAFE, SharedDispatcher
from core.memory_bootstrap import (
    MEMORY_BOOTSTRAP_REQUEST_SCHEMA,
    MemoryBootstrapError,
    MemoryBootstrap,
)
from core.memory_scope_resolver import MemoryScopeResolutionError, task_transition_hash
from core.runner_private_memory_executor import (
    HERMES_MEMORY_GATEWAY_SMOKE_LOOKUP_KEY,
    HERMES_MEMORY_GATEWAY_SMOKE_NAMESPACE,
    HERMES_MEMORY_GATEWAY_SMOKE_OPERATIONS,
    HERMES_MEMORY_GATEWAY_SMOKE_PROJECT_ID,
    MEMORY_GATEWAY_CONTRACT_VERSION,
    MEMORY_GATEWAY_RESPONSE_SCHEMA,
    MemoryGateway,
    capability_token,
    execute_hermes_memory_gateway_smoke as _execute_hermes_memory_gateway_smoke,
    hermes_memory_gateway_smoke_bounded_count as _executor_hermes_memory_gateway_smoke_bounded_count,
    hermes_memory_gateway_smoke_bounded_ref as _executor_hermes_memory_gateway_smoke_bounded_ref,
    hermes_memory_gateway_smoke_exact_summary as _executor_hermes_memory_gateway_smoke_exact_summary,
    hermes_memory_gateway_smoke_failure as _executor_hermes_memory_gateway_smoke_failure,
    hermes_memory_gateway_smoke_packet as _executor_hermes_memory_gateway_smoke_packet,
    hermes_memory_gateway_smoke_proposal as _executor_hermes_memory_gateway_smoke_proposal,
    hermes_memory_gateway_smoke_report_lines as _executor_hermes_memory_gateway_smoke_report_lines,
    hermes_memory_gateway_smoke_run_and_validate as _executor_hermes_memory_gateway_smoke_run_and_validate,
    hermes_memory_gateway_smoke_validate_common as _executor_hermes_memory_gateway_smoke_validate_common,
    hermes_memory_gateway_smoke_validate_isolation as _executor_hermes_memory_gateway_smoke_validate_isolation,
    hermes_memory_gateway_smoke_validate_payload as _executor_hermes_memory_gateway_smoke_validate_payload,
)
from core.skeleton_memory import SkeletonMemory
from core.telegram_approval_buttons import build_pr_ready_card_payload


QUEUE_REPOSITORY = "alanua/Skeleton"
REPO = QUEUE_REPOSITORY
RUNNER_GITHUB_ACTOR_ENV = "SKELETON_RUNNER_GITHUB_ACTOR"
RUNNER_MODE_ENV = "SKELETON_RUNNER_MODE"
RUNNER_VNEXT_MODE_ENV = "SKELETON_RUNNER_VNEXT_MODE"
RUNNER_VNEXT_STATE_ROOT_ENV = "SKELETON_RUNNER_VNEXT_STATE_ROOT"
RUNNER_VNEXT_LEDGER_DB_ENV = "SKELETON_RUNNER_VNEXT_LEDGER_DB"
RUNNER_VNEXT_LEASE_DB_ENV = "SKELETON_RUNNER_VNEXT_LEASE_DB"
RUNNER_VNEXT_NODE_SNAPSHOT_JSON_ENV = "SKELETON_RUNNER_VNEXT_NODE_SNAPSHOT_JSON"
RUNNER_SHADOW_MODE_ENV = "SKELETON_RUNNER_SHADOW_MODE"
RUNNER_MODE_OFF = "off"
RUNNER_MODE_SHADOW = "shadow"
RUNNER_MODE_ENFORCE = "enforce"
RUNNER_MODES = frozenset((RUNNER_MODE_OFF, RUNNER_MODE_SHADOW, RUNNER_MODE_ENFORCE))
UNIVERSAL_RUNNER_ALLOWED_STATUS = "allowed"
LAST_RUNNER_SHADOW_RECEIPT: dict[str, object] | None = None
LAST_RUNNER_VNEXT_RECEIPT: dict[str, object] | None = None
_CURRENT_QUEUE_REPOSITORY: ContextVar[str] = ContextVar(
    "CURRENT_QUEUE_REPOSITORY", default=QUEUE_REPOSITORY
)
RUNNER_VNEXT_NODE_SNAPSHOT_SCHEMA = "skeleton.runner_vnext_node_capability_snapshot.v1"
RUNNER_VNEXT_CODEGEN_NODE_ID = "node:runner-vnext-codegen-runtime"
RUNNER_VNEXT_CODEGEN_ROUTE_RANK = 0
RUNNER_VNEXT_NODE_SNAPSHOT_MAX_TTL_SECONDS = 60.0
RUNNER_VNEXT_READONLY_PREFLIGHT_TASK_ID = "runner_vnext_readonly_preflight"
RUNNER_VNEXT_PREPARE_RUNTIME_STATE_TASK_ID = "runner_vnext_prepare_runtime_state_v1"
RUNNER_VNEXT_EXTERNAL_ATTESTATION_TASK_ID = "runner_vnext_external_attestation"
RUNNER_VNEXT_EXACT_GREEN_CANARY_TASK_ID = "runner_vnext_exact_green_canary"
RUNNER_VNEXT_PREFLIGHT_SCHEMA = "skeleton.runner_vnext_readonly_preflight_receipt.v1"
RUNNER_VNEXT_PREPARE_RUNTIME_STATE_SCHEMA = (
    "skeleton.runner_vnext_prepare_runtime_state_receipt.v1"
)
RUNNER_VNEXT_EXTERNAL_ATTESTATION_PROFILE = "green_diagnostic_v1"
RUNNER_VNEXT_EXTERNAL_ATTESTATION_FILENAME = "runner-vnext-external-attestation.json"
RUNNER_VNEXT_FIXED_PRIVATE_STATE_ROOT = Path("/var/lib/skeleton/runner-vnext")
RUNNER_VNEXT_FIXED_PRIVATE_ENV_FILE = Path("/etc/skeleton-runner.env")
RUNNER_VNEXT_FIXED_PRIVATE_LEDGER_DB = (
    RUNNER_VNEXT_FIXED_PRIVATE_STATE_ROOT / "operation-ledger.sqlite3"
)
RUNNER_VNEXT_FIXED_PRIVATE_LEASE_DB = (
    RUNNER_VNEXT_FIXED_PRIVATE_STATE_ROOT / "lane-leases.sqlite3"
)
RUNNER_VNEXT_PRIVATE_STATE_ROOT = RUNNER_VNEXT_FIXED_PRIVATE_STATE_ROOT
RUNNER_VNEXT_PRIVATE_LEDGER_DB = RUNNER_VNEXT_FIXED_PRIVATE_LEDGER_DB
RUNNER_VNEXT_PRIVATE_LEASE_DB = RUNNER_VNEXT_FIXED_PRIVATE_LEASE_DB
RUNNER_VNEXT_PRIVATE_ENV_FILE = RUNNER_VNEXT_FIXED_PRIVATE_ENV_FILE
RUNNER_LEGACY_SERVICE_UNIT = "skeleton-runner-poll.service"
RUNNER_LEGACY_TIMER_UNIT = "skeleton-runner-poll.timer"
RUNNER_VNEXT_CODEGEN_CAPABILITIES = (
    "repository_read",
    "repository_write_allowlisted",
    "test_execution",
)
_RUNNER_VNEXT_NODE_SNAPSHOT_KEYS = frozenset(
    (
        "schema",
        "node_id",
        "generation",
        "route_rank",
        "capabilities",
        "supported_adapters",
        "supported_lanes",
        "privacy_classes",
        "resource_patterns",
        "observed_at",
        "expires_at",
        "attestation_ref",
    )
)


def trusted_runner_comment_authors() -> frozenset[str]:
    actors = {
        QUEUE_REPOSITORY.split("/", 1)[0].lower(),
        "github-actions[bot]",
    }
    configured = os.environ.get(RUNNER_GITHUB_ACTOR_ENV, "").strip().lower()
    if configured:
        actors.add(configured)
    return frozenset(actors)


LABEL_READY = "runner:ready"
LABEL_PRIORITY_1 = "runner:priority-1"
LABEL_RUN_NOW = "queue:RUN_NOW"
LABEL_RUNNING = "runner:running"
LABEL_DONE = "runner:done"
LABEL_BLOCKED = "runner:blocked"
LABEL_NEEDS_OPERATOR = "runner:needs-operator"
LABEL_AGENT_TASK = "agent:task"
LABEL_WAITING_DEPENDENCY = "runner:waiting-dependency"
RECOVERABLE_BLOCKED_SELF_HEAL_OVERRIDE_HASH = one_time_override_hash(
    {"kind": "recoverable_blocked_dirty_continuation", "version": 2}
)
RUNNER_LANE_LABELS = {
    "default": "runner:lane:default",
    "lane-1": "runner:lane:lane-1",
    "lane-2": "runner:lane:lane-2",
}
RUNNER_LANE_LABEL_DESCRIPTIONS = {
    "default": "Visible default Runner lane marker",
    "lane-1": "Visible Runner lane-1 marker",
    "lane-2": "Visible Runner lane-2 marker",
}
FINAL_LABELS_BY_STATUS = {
    "DONE": LABEL_DONE,
    "BLOCKED": LABEL_BLOCKED,
}
ACTIVE_EXECUTION_LABELS = frozenset((LABEL_READY, LABEL_RUN_NOW, LABEL_RUNNING))
TERMINAL_RUNNER_LABELS = frozenset((LABEL_DONE, LABEL_BLOCKED))
POLL_INTERVAL = 60
DEFAULT_WORKDIR = Path(__file__).resolve().parents[1]
DEFAULT_WORKTREE_ROOT = Path("/home/agent/agent-dev/worktrees/skeleton")
PROJECT_TREE_PATH = ROOT / "PROJECT_TREE.yaml"
MAX_COMMENT_LENGTH = 60000
BLOCKED_CODEX_OUTPUT_LIMIT = 4000
RUNTIME_ARTIFACTS = (
    "core/__pycache__",
    "tests/__pycache__",
    "scripts/__pycache__",
    ".codex",
)
TELEGRAM_API_BASE = "https://api.telegram.org"
TELEGRAM_TIMEOUT_SECONDS = 10
TELEGRAM_CALLBACK_DATA_LIMIT = 64
TELEGRAM_CALLBACK_HMAC_ENV = "SKELETON_TG_CALLBACK_HMAC_SECRET"
CODEX_MODEL_ENV = "SKELETON_CODEX_MODEL"
CODEGEN_BOOKKEEPING_ROOT_ENV = "SKELETON_CODEGEN_BOOKKEEPING_ROOT"
RUNNER_CODEX_PRIMARY_CODEGEN_TIMEOUT_SECONDS = 600
RUNNER_PRIVATE_MEMORY_ROOT_ENV = "SKELETON_RUNNER_PRIVATE_MEMORY_ROOT"
RUNNER_PRIVATE_MEMORY_DATASET_ENV = "SKELETON_RUNNER_PRIVATE_MEMORY_DATASET"
RUNNER_PRIVATE_MEMORY_REFS_ENV = "SKELETON_RUNNER_PRIVATE_MEMORY_REFS"
RUNNER_PRIVATE_MEMORY_REQUIRED_ENV = "SKELETON_RUNNER_PRIVATE_MEMORY_REQUIRED"
RUNNER_BRANCH_ENV = "SKELETON_RUNNER_BRANCH"
TELEGRAM_CARD_TEST_SUMMARY = "Runner pytest completed before draft PR creation."
TELEGRAM_CARD_RISK_SUMMARY = "Review the changed-file list before approval."
TELEGRAM_PR_READY_BUTTON_LABELS = {
    "approve": "Схвалити",
    "reject": "Відхилити",
    "details": "Деталі",
    "open_pr": "Відкрити PR",
}
RUNTIME_MAINTENANCE_MODE = "RUNTIME_MAINTENANCE_TASK"
SYNC_TELEGRAM_CALLBACK_POLLER_RUNTIME = "sync_telegram_callback_poller_runtime"
ENSURE_TELEGRAM_CALLBACK_LOCAL_CONFIG = "ensure_telegram_callback_local_config"
CHECK_PROJECT_CHECKOUT = "check_project_checkout"
CHECK_SKELETON_FRESHNESS = "check_skeleton_freshness"
RUNTIME_SYNC_MAIN = "runtime_sync_main"
RECOVER_SKELETON_CHECKOUT = "recover_skeleton_checkout"
ENSURE_PROJECT_CHECKOUT = "ensure_project_checkout"
VALIDATE_PR_BRANCH = "validate_pr_branch"
PREFLIGHT_PR_REFRESH = "preflight_pr_refresh"
HERMES_WORKER_PREFLIGHT = "hermes_worker_preflight"
HERMES_MEMORY_GATEWAY_SMOKE = "hermes_memory_gateway_smoke"
MEMPALACE_SYNTHETIC_RUNTIME_SMOKE = "mempalace_synthetic_runtime_smoke"
PRIVATE_MEMORY_HEALTHCHECK = "private_memory_healthcheck"
HERMES_PRIVATE_MEMORY_BRIDGE_CHECK = "hermes_private_memory_bridge_check"
INSTALL_GRAPHIFY_RUNTIME = "install_graphify_runtime"
PREPARE_AUFMASS_PRIVATE_RUNTIME = "prepare_aufmass_private_runtime"
RUN_AUFMASS_PRIVATE_DXF_REVIEW = "run_aufmass_private_dxf_review"
SUMMARIZE_AUFMASS_PRIVATE_REVIEW = "summarize_aufmass_private_review"
BUILD_AUFMASS_PRIVATE_SHORTLIST = "build_aufmass_private_shortlist"
BUILD_AUFMASS_PRIVATE_AREA_SCHEDULE = "build_aufmass_private_area_schedule"
INSPECT_PR_MERGEABILITY = "inspect_pr_mergeability"
BACKFILL_SKELETON_MEMORY_RECENT = "backfill_skeleton_memory_recent"
REPLENISH_RUNNER_QUEUE = "replenish_runner_queue"
CONTROL_PLANE_SELF_HEALING_RECOVERY = "control_plane_self_healing_recovery"
_QUEUE_RECOVERY_CANDIDATE_OVERRIDE: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "skeleton_queue_recovery_candidate_override",
    default=None,
)
_QUEUE_RECOVERY_SOURCE: ContextVar[str] = ContextVar(
    "skeleton_queue_recovery_source",
    default="compat",
)
_CURRENT_MAINTENANCE_TASK_ID: ContextVar[str | None] = ContextVar(
    "skeleton_current_maintenance_task_id",
    default=None,
)
_CURRENT_MAINTENANCE_ISSUE_NUMBER: ContextVar[int | None] = ContextVar(
    "skeleton_current_maintenance_issue_number",
    default=None,
)
INSPECT_ISSUE_WORKTREE_FOR_PUBLISH = "inspect_issue_worktree_for_publish"
PUBLISH_ISSUE_WORKTREE_PR = "publish_issue_worktree_pr"
PUBLISH_EXISTING_ISSUE_WORKTREE = "publish_existing_issue_worktree"
PUBLISH_ISSUE_WORKTREE_TO_EXISTING_PR = "publish_issue_worktree_to_existing_pr"
OVERLAY_REGISTERED_WORKTREE_TO_EXISTING_PR = "overlay_registered_worktree_to_existing_pr"
PUBLISH_REGISTERED_TARGET_FAST_FORWARD = "publish_registered_target_fast_forward"
PUBLISH_TARGET_PROJECT_ISSUE_WORKTREE_PR = "publish_target_project_issue_worktree_pr"
PUBLISH_CONTAINER_VALIDATION_WORKTREE = "publish_container_validation_worktree"
QUARANTINE_STALE_CLEAN_SKELETON_WORKTREES = (
    "quarantine_stale_clean_skeleton_worktrees"
)
HOME_EDGE_01_READ_ONLY_DIAGNOSTIC = "home_edge_01_read_only_diagnostic"
HOME_EDGE_01_LAN_INVENTORY_READ_ONLY = "home_edge_01_lan_inventory_read_only"
HOME_EDGE_AUDIT_PERSIST_V1 = "home_edge_audit_persist_v1"
HOME_EDGE_01_DEBIAN_MEDIA_BOOTSTRAP_V1 = "home_edge_01_debian_media_bootstrap_v1"
HOME_EDGE_01_POST_MIGRATION_RECONCILE_V1 = "home_edge_01_post_migration_reconcile_v1"
HOME_EDGE_01_MEDIA_SOURCE_SNAPSHOT_V1 = "home_edge_01_media_source_snapshot_v1"
HOME_EDGE_01_ESP_LAB_STAGE1_ACTIVATION_V1 = (
    HOME_EDGE_ESP_LAB_STAGE1_ACTIVATION_TASK_ID
)
HOME_EDGE_01_ESP_LAB_STAGE1_SIGNER_INSTALL_V1 = (
    HOME_EDGE_ESP_LAB_STAGE1_SIGNER_INSTALL_TASK_ID
)
MAIL_GMAIL_PRIMARY_REGISTERED_ACTIVATION = "mail_gmail_primary_registered_activation_v1"
SKELETON_CONTROL_MCP_HETZNER_ACTIVATE_V1 = (
    "skeleton_control_mcp_hetzner_activate_v1"
)
RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_V1 = (
    "runner_controller_refresh_trust_anchor_bundle_v1"
)
RUNNER_CODEX_PRIMARY_HEALTH_PROBE = "runner_codex_primary_health_probe"
RUNNER_CODEX_PRIMARY_HEALTH_TOKEN = "CODEX_HEALTH_OK"
RUNNER_CODEX_PRIMARY_HEALTH_TIMEOUT_SECONDS = 120
RUNNER_CODEX_PRIMARY_HEALTH_SCHEMA = (
    "skeleton.runner_codex_primary_health_probe_receipt.v1"
)
RUNTIME_MAINTENANCE_TASK_IDS = frozenset(
    (
        MAIL_GMAIL_READONLY_CANARY_TASK_ID,
        MAIL_GMAIL_PRIMARY_REGISTERED_ACTIVATION,
        SYNC_TELEGRAM_CALLBACK_POLLER_RUNTIME,
        ENSURE_TELEGRAM_CALLBACK_LOCAL_CONFIG,
        CHECK_PROJECT_CHECKOUT,
        CHECK_SKELETON_FRESHNESS,
        RUNTIME_SYNC_MAIN,
        RECOVER_SKELETON_CHECKOUT,
        ENSURE_PROJECT_CHECKOUT,
        VALIDATE_PR_BRANCH,
        PREFLIGHT_PR_REFRESH,
        HERMES_WORKER_PREFLIGHT,
        HERMES_MEMORY_GATEWAY_SMOKE,
        LOOP_ENGINE_PACKET,
        MEMPALACE_SYNTHETIC_RUNTIME_SMOKE,
        PRIVATE_MEMORY_HEALTHCHECK,
        ACTIVATE_FIVE_LAYER_PRIVATE_MEMORY,
        HERMES_PRIVATE_MEMORY_BRIDGE_CHECK,
        PRIVATE_MEMORY_PHASE_A_INVENTORY,
        INSTALL_GRAPHIFY_RUNTIME,
        PREPARE_AUFMASS_PRIVATE_RUNTIME,
        RUN_AUFMASS_PRIVATE_DXF_REVIEW,
        SUMMARIZE_AUFMASS_PRIVATE_REVIEW,
        BUILD_AUFMASS_PRIVATE_SHORTLIST,
        BUILD_AUFMASS_PRIVATE_AREA_SCHEDULE,
        INSPECT_PR_MERGEABILITY,
        BACKFILL_SKELETON_MEMORY_RECENT,
        REPLENISH_RUNNER_QUEUE,
        CONTROL_PLANE_SELF_HEALING_RECOVERY,
        INSPECT_ISSUE_WORKTREE_FOR_PUBLISH,
        PUBLISH_ISSUE_WORKTREE_PR,
        PUBLISH_EXISTING_ISSUE_WORKTREE,
        PUBLISH_ISSUE_WORKTREE_TO_EXISTING_PR,
        OVERLAY_REGISTERED_WORKTREE_TO_EXISTING_PR,
        PUBLISH_REGISTERED_TARGET_FAST_FORWARD,
        PUBLISH_TARGET_PROJECT_ISSUE_WORKTREE_PR,
        PUBLISH_CONTAINER_VALIDATION_WORKTREE,
        QUARANTINE_STALE_CLEAN_SKELETON_WORKTREES,
        HOME_EDGE_01_READ_ONLY_DIAGNOSTIC,
        HOME_EDGE_01_LAN_INVENTORY_READ_ONLY,
        HOME_EDGE_AUDIT_PERSIST_V1,
        HOME_EDGE_01_DEBIAN_MEDIA_BOOTSTRAP_V1,
        HOME_EDGE_01_POST_MIGRATION_RECONCILE_V1,
        HOME_EDGE_01_MEDIA_SOURCE_SNAPSHOT_V1,
        HOME_EDGE_01_ESP_LAB_STAGE1_ACTIVATION_V1,
        HOME_EDGE_01_ESP_LAB_STAGE1_SIGNER_INSTALL_V1,
        "runner_controller_repair_codex_state_mount_v1",
        SKELETON_CONTROL_MCP_HETZNER_ACTIVATE_V1,
        RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_V1,
        RUNNER_CODEX_PRIMARY_HEALTH_PROBE,
        RUNNER_VNEXT_READONLY_PREFLIGHT_TASK_ID,
        RUNNER_VNEXT_PREPARE_RUNTIME_STATE_TASK_ID,
        RUNNER_VNEXT_EXTERNAL_ATTESTATION_TASK_ID,
        RUNNER_VNEXT_EXACT_GREEN_CANARY_TASK_ID,
        BUILD_AND_LOCAL_OTA_OPERATION,
        PREPARE_PRIVATE_STATIC_SITE_HANDOFF,
        DEPLOY_PRIVATE_STATIC_SITE,
    )
)
PUBLISH_ONLY_MAINTENANCE_TASK_IDS = frozenset(
    (
        INSPECT_ISSUE_WORKTREE_FOR_PUBLISH,
        PUBLISH_ISSUE_WORKTREE_PR,
        PUBLISH_EXISTING_ISSUE_WORKTREE,
        PUBLISH_ISSUE_WORKTREE_TO_EXISTING_PR,
        OVERLAY_REGISTERED_WORKTREE_TO_EXISTING_PR,
        PUBLISH_REGISTERED_TARGET_FAST_FORWARD,
        PUBLISH_TARGET_PROJECT_ISSUE_WORKTREE_PR,
        PUBLISH_CONTAINER_VALIDATION_WORKTREE,
    )
)
ROUTE_APPROVAL_KIND_GENERIC = "generic"
ROUTE_APPROVAL_KIND_PROTECTED = "protected"
ROUTE_APPROVAL_KIND_RECOVERY = "recovery"
TRUSTED_GENERIC_APPROVAL_REFERENCES = frozenset(
    (
        "GENERIC_RUNNER_REPAIR_TEST_MERGE_RUNTIME_SYNC_20260715",
    )
)
TRUSTED_PROTECTED_APPROVAL_REFERENCES = frozenset(
    (
        "EXPLICIT_PROTECTED_RUNNER_REPAIR_TEST_MERGE_RUNTIME_SYNC_20260715",
    )
)
TRUSTED_RECOVERY_APPROVAL_REFERENCES = frozenset(
    (
        "EXPLICIT_RECOVERY_RUNNER_REPAIR_TEST_MERGE_RUNTIME_SYNC_20260715",
    )
)
TRUSTED_APPROVAL_COMMENT_IDS_BY_REFERENCE = {
    "GENERIC_RUNNER_REPAIR_TEST_MERGE_RUNTIME_SYNC_20260715": "5002100944",
    "EXPLICIT_PROTECTED_RUNNER_REPAIR_TEST_MERGE_RUNTIME_SYNC_20260715": "5002100945",
    "EXPLICIT_RECOVERY_RUNNER_REPAIR_TEST_MERGE_RUNTIME_SYNC_20260715": "5002100946",
}
RECOVERY_ONLY_MAINTENANCE_TASK_IDS = frozenset(
    (
        OVERLAY_REGISTERED_WORKTREE_TO_EXISTING_PR,
    )
)
PROTECTED_MAINTENANCE_TASK_IDS = frozenset(
    (
        SYNC_TELEGRAM_CALLBACK_POLLER_RUNTIME,
        ENSURE_TELEGRAM_CALLBACK_LOCAL_CONFIG,
        RUNTIME_SYNC_MAIN,
        RECOVER_SKELETON_CHECKOUT,
        ENSURE_PROJECT_CHECKOUT,
        PREFLIGHT_PR_REFRESH,
        LOOP_ENGINE_PACKET,
        BACKFILL_SKELETON_MEMORY_RECENT,
        INSTALL_GRAPHIFY_RUNTIME,
        PREPARE_AUFMASS_PRIVATE_RUNTIME,
        RUN_AUFMASS_PRIVATE_DXF_REVIEW,
        SUMMARIZE_AUFMASS_PRIVATE_REVIEW,
        BUILD_AUFMASS_PRIVATE_SHORTLIST,
        BUILD_AUFMASS_PRIVATE_AREA_SCHEDULE,
        QUARANTINE_STALE_CLEAN_SKELETON_WORKTREES,
        REPLENISH_RUNNER_QUEUE,
        RUNNER_CODEX_PRIMARY_HEALTH_PROBE,
        RUNNER_VNEXT_PREPARE_RUNTIME_STATE_TASK_ID,
        RUNNER_VNEXT_EXTERNAL_ATTESTATION_TASK_ID,
        RUNNER_VNEXT_EXACT_GREEN_CANARY_TASK_ID,
    )
)
CONTAINER_VALIDATION_SOURCE_ISSUE = 1667
CONTAINER_VALIDATION_BRANCH = "runner/issue-1667"
CONTAINER_VALIDATION_BASE_BRANCH = "main"
CONTAINER_VALIDATION_WORKTREE_ID = "issue-1667"
CONTAINER_VALIDATION_PUBLISH_FILES = (
    ".github/workflows/container-package-validation.yml",
    "docs/CONTAINER_PACKAGE_VALIDATION.md",
    "tests/test_container_package_validation_workflow.py",
)
AUFMASS_PRIVATE_PROJECT_ID = "aufmass_private"
AUFMASS_PRIVATE_REGISTERED_REPO = "private/aufmass"
AUFMASS_PRIVATE_SOURCE_PACK_MANIFEST = "source_pack_manifest.json"
AUFMASS_PRIVATE_AUTOMATION_REGISTRY = "automation_registry.private.json"
AUFMASS_PRIVATE_AUTOMATION_REGISTRY_SCHEMA = (
    "skeleton.aufmass_private_automation_registry.v1"
)
AUFMASS_PRIVATE_REQUIRED_MODULES = (
    "core.aufmass_engine",
    "core.aufmass_exporter",
    "core.aufmass_manual_adapter",
    "core.aufmass_source_pack",
    "scripts.aufmass_private_pilot_run",
)
AUFMASS_PRIVATE_OPTIONAL_DXF_MODULE = "ezdxf"
RUNNER_PROJECT_CHECKOUT_BASE = Path("/home/agent/agent-dev")
RUNNER_ALLOWED_TARGET_PATH_BASES = (
    RUNNER_PROJECT_CHECKOUT_BASE / "repos",
    RUNNER_PROJECT_CHECKOUT_BASE / "worktrees",
)
PR_BRANCH_VALIDATION_WORKTREE_DIR = "validate-pr-branch"
PR_BRANCH_VALIDATION_PROFILES = {
    "full_pytest": (("python3", "-m", "pytest", "-q"),),
    "runner_exact_base": (
        ("python3", "-m", "pytest", "-q", "tests/test_runner_poll_github_tasks.py"),
        ("python3", "-m", "pytest", "-q"),
        (
            "python3",
            "-m",
            "py_compile",
            "scripts/runner_poll_github_tasks.py",
            "tests/test_runner_poll_github_tasks.py",
        ),
        ("git", "diff", "--check", "{validated_base_sha}...HEAD"),
    ),
    "knowledge_intake": (
        ("python3", "-m", "pytest", "-q", "tests/test_knowledge_intake.py"),
        ("python3", "-m", "pytest", "-q"),
    ),
    "time_ledger_stage1": (
        ("python3", "-m", "pytest", "-q", "tests/test_time_ledger.py"),
        (
            "python3",
            "-m",
            "py_compile",
            "api/services/time_ledger.py",
            "api/services/arbzg_policy.py",
            "tests/test_time_ledger.py",
        ),
    ),
    # Commands for the path-selected profiles are completed from the exact
    # changed-file set by _validation_policy().  They are deliberately not
    # accepted from issue prose.
    "docs_only": (),
    "exo_panel_focused": (),
}
VALIDATION_EXPLICIT_FULL_GATE_PROFILES = frozenset(
    {"full_pytest", "runner_exact_base", "knowledge_intake", "time_ledger_stage1"}
)
VALIDATION_DOC_SUFFIXES = frozenset({".md", ".mdx", ".rst", ".txt"})
VALIDATION_EXO_PANEL_SUFFIXES = frozenset(
    {".js", ".mjs", ".cjs", ".css", ".html", ".json"}
)
VALIDATION_EXO_SHARED_PARTS = frozenset(
    {
        "api", "auth", "backend", "config", "core", "database", "db",
        "dependencies", "migrations", "runner", "schema", "security",
        "server", "shared",
    }
)
VALIDATION_DEPENDENCY_FILES = frozenset(
    {
        "package.json", "package-lock.json", "npm-shrinkwrap.json",
        "pnpm-lock.yaml", "yarn.lock", "pyproject.toml", "requirements.txt",
    }
)
VALIDATE_PR_BRANCH_ROUTE_SAFE_EXCEPTIONS = (
    OSError,
    subprocess.SubprocessError,
)
VALIDATION_FAILED_OUTPUT_LIMIT = 4000
VALIDATION_FAILED_OUTPUT_TRUNCATED_MARKER = (
    "[Runner validation output truncated to 4000 characters.]"
)
QUARANTINE_REMOVE_FAILED_OUTPUT_LIMIT = 1200
QUARANTINE_REMOVE_FAILED_OUTPUT_TRUNCATED_MARKER = (
    "[Runner quarantine remove output truncated to 1200 characters.]"
)
TELEGRAM_APPROVED_PR_MERGE_MODE = "TELEGRAM_APPROVED_PR_MERGE"
TELEGRAM_APPROVED_PR_MERGE_ACTION = "squash"
TELEGRAM_CALLBACK_POLLER_SERVICE = "skeleton-telegram-callback-poll.service"
TELEGRAM_CALLBACK_POLLER_TIMER = "skeleton-telegram-callback-poll.timer"
TELEGRAM_CALLBACK_LOCAL_CONFIG = "/etc/skeleton-runner.env"
TELEGRAM_CALLBACK_POLLER_RUNTIME_FILES = (
    "scripts/telegram_callback_poller.py",
    f"scripts/{TELEGRAM_CALLBACK_POLLER_SERVICE}",
    f"scripts/{TELEGRAM_CALLBACK_POLLER_TIMER}",
)

_HEAD_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_SKELETON_RECOVERABLE_BRANCH_RE = re.compile(r"^runner/issue-[1-9][0-9]*$")
_SAFE_TARGET_BASE_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,159}$")
_REGISTERED_OVERLAY_PUBLIC_REST_REPO = "alanua/Skeleton"
_REGISTERED_OVERLAY_PUBLIC_REST_HOST = "api.github.com"
_REGISTERED_OVERLAY_PUBLIC_REST_TIMEOUT_SECONDS = 8
_REGISTERED_OVERLAY_PUBLIC_REST_PR_BYTES = 262_144
_REGISTERED_OVERLAY_PUBLIC_REST_FILES_BYTES = 262_144
_REGISTERED_OVERLAY_PUBLIC_REST_FILE_PAGE_CAP = 10
_REGISTERED_OVERLAY_PUBLIC_REST_FILE_COUNT_CAP = 1_000
_REGISTERED_OVERLAY_PUBLIC_REST_HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "skeleton-runner-registered-overlay",
}
_CALLBACK_DIGEST_RE = re.compile(r"^[0-9a-f]{12}$")
_BLOCKED_OUTPUT_MARKERS = (
    "BLOCKED",
    "Blocked:",
    "missing capability",
    "wrong worktree",
    "not target repo",
    "writer unavailable",
    "cancelled",
    "no build files",
    "PlatformIO not available",
    "no firmware",
    "assigned worktree is not target",
)
_BLOCKED_OUTPUT_MARKER_RES = tuple(
    re.compile(r"^\s*BLOCKED\s*:", re.IGNORECASE | re.MULTILINE)
    if marker == "BLOCKED"
    else re.compile(rf"(?<!\w){re.escape(marker)}(?!\w)", re.IGNORECASE)
    for marker in _BLOCKED_OUTPUT_MARKERS
)
_FINAL_STATUS_LINE_RE = re.compile(
    r"^\s*(DONE|BLOCKED|NEEDS_OPERATOR)\b:?", re.IGNORECASE
)
_FINAL_STATUS_DELIVERY_LINE_RE = re.compile(
    r"^\s*(DONE|BLOCKED|NEEDS_OPERATOR)\s*:", re.IGNORECASE
)
_FINAL_RESULT_LINE_RE = re.compile(
    r"^\s*RESULT:\s*(?P<result>DONE|BLOCKED|NEEDS_OPERATOR)\b", re.IGNORECASE
)
_REPORT_OPERATOR_REQUIRED_RE = re.compile(
    r"^\s*(?:RESULT:\s*)?NEEDS_OPERATOR\b:?", re.IGNORECASE | re.MULTILINE
)
_LOCAL_WORKTREE_DONE_PREFIX = (
    "DONE: Codex completed successfully in the local target-project worktree."
)
_LOCAL_WORKTREE_BOUNDED_FINALIZATION_EVIDENCE = (
    "Local worktree bounded finalization: success"
)
_CODEX_TRANSCRIPT_TAIL_RE = re.compile(
    r"(?m)^(?:Reading additional input from stdin\.\.\.|OpenAI Codex v)"
)
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_ENV_ASSIGNMENT_LINE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{1,80}=.*$")
_SENSITIVE_OUTPUT_VALUE_RE = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASS|KEY|CREDENTIAL|AUTH)"
    r"[A-Z0-9_]*)\s*=\s*([^\s]+)"
)
_MAINTENANCE_TOP_LEVEL_STATUS_RE = re.compile(
    r"^\s*(DONE|BLOCKED|NEEDS_OPERATOR)\b:?", re.IGNORECASE
)
_MAINTENANCE_SENSITIVE_VALUE_RE = re.compile(
    r"(?i)(?:token|secret|api_key|access_key|password|credential|private_key|bearer|authorization)"
)
_MAINTENANCE_ASSIGNMENT_KEY_RE = re.compile(
    r"^[a-z][a-z0-9_]{0,80}$"
)
_MAINTENANCE_SYMBOLIC_VALUE_RE = re.compile(
    r"^[A-Za-z0-9._:+,@/\[\]{}()#-]+$"
)
_MAINTENANCE_PR_URL_KEYS = frozenset(
    {"draft_pr_url", "existing_pr_url", "pr_url"}
)
_MAINTENANCE_FORBIDDEN_STATUS_KEYS = frozenset(
    {
        "checkout_path",
        "exception",
        "failed_command",
        "issue_worktree",
        "private_workspace",
        "raw_output",
        "stderr",
        "stdout",
        "traceback",
        "worktree_root",
    }
)
_MAINTENANCE_PUBLIC_STATUS_KEYS = frozenset(
    {
        "accepted",
        "action",
        "ahead_by",
        "allowed_files_count",
        "allowed_untracked_files",
        "allowed_untracked_files_count",
        "attempt",
        "approved_override_hash",
        "approval_status",
        "approved_head_sha",
        "artifact_count",
        "artifact_id",
        "actions_executed",
        "auth_binding_present",
        "auth_mode",
        "audit_id",
        "audit_persist_status",
        "audit_receipt_hash",
        "autologin_status",
        "aggregate_source_repaired",
        "aggregate_status",
        "base_branch",
        "base_ref_oid",
        "base_ref",
        "base_sha",
        "behind_by",
        "blocked_write_status",
        "branch",
        "build_ms",
        "canon_note",
        "canonical_memory_post_step",
        "canaries_executed",
        "candidate_count",
        "ready_depth_before",
        "selected_count",
        "selected_model",
        "selected_issues",
        "waiting_dependency_count",
        "telegram_notifications",
        "chat_export_candidate_count",
        "changed_file",
        "changed_file_count",
        "changed_files",
        "final_postcheck_receipt_hash",
        "failure_class",
        "failure_key",
        "fallback_invoked",
        "private_artifact_hash_matches",
        "private_artifact_written",
        "changed_files_count",
        "changed_tracked_files",
        "changed_tracked_files_count",
        "check",
        "checkout_clean",
        "checkout_head_sha",
        "checkout_path",
        "checkout_sync_state",
        "context_hash",
        "certificate_sha256_fingerprint",
        "command_unavailable_reason",
        "content_files_read",
        "compare_ahead_by",
        "compare_behind_by",
        "compare_state",
        "compare_status",
        "canonical_write_enabled",
        "constructed_head_sha",
        "conflict_status",
        "current_branch",
        "current_brother_guard_timer_status",
        "current_brother_service_status",
        "decision_records_skipped",
        "decision_records_written",
        "decision",
        "delegated_merge_verdict",
        "degraded",
        "diagnostic_count",
        "device_count",
        "document_candidate_count",
        "display_manager_status",
        "responsive_count",
        "gateway_presence",
        "gateway_postcheck_status",
        "gateway_status",
        "gallery_status",
        "service_category_counts",
        "risk_flags",
        "usb_modem_health_requirement",
        "internet_path_expectation",
        "gateway_modem_internals",
        "private_details",
        "disk_bytes",
        "draft",
        "draft_pr",
        "draft_pr_url",
        "dxf_source_count",
        "error_class",
        "env_file_bound",
        "event",
        "excluded_infrastructure_cache_name_count",
        "excluded_secret_like_count",
        "external_side_effects_executed",
        "activation_executed",
        "action_present",
        "authoritative_stores_initialized",
        "dependency_installed_by_operation",
        "device_canary",
        "exact_base_changed_files_count",
        "evidence_ref",
        "executable_available",
        "existing_pr_lookup",
        "existing_pr_head_sha",
        "existing_pr_url",
        "expected_current_sha_equal",
        "expected_existing_pr_head_sha",
        "expected_branch",
        "expected_main_sha",
        "expected_head_sha",
        "expected_pr_head_branch",
        "expected_pr_head_sha",
        "expected_source_branch",
        "expected_target_branch",
        "expected_target_head_sha",
        "expires_at",
        "exit_code",
        "explicit_recovery_route",
        "executor_receipt_hash",
        "exact_current_main",
        "file_on_main",
        "final_clean_state",
        "files_on_main_count",
        "gated_heartbeat_status",
        "gated_note_status",
        "git_worktree_list_registers_path",
        "git_worktree_list_status",
        "github_main_sha",
        "github_main_source_of_truth",
        "graphify_version",
        "head_branch",
        "head_ref",
        "head_repository",
        "head_sha",
        "health_route_present",
        "hermes_bridge_status",
        "hermes_gateway_contract",
        "hermes_memory_operation_count",
        "hermes_memory_smoke_status",
        "host_id_sha256_12",
        "handoff_ref",
        "idempotent_reuse",
        "input_row_count",
        "input_table_count",
        "installed_skill_platform_count",
        "installed_artifacts_verified",
        "installer_sha256",
        "inventory_schema",
        "issue_number",
        "issue_worktree",
        "issue_worktree_id",
        "kernel_release",
        "ledger_events_written",
        "legacy_runner_touched",
        "legacy_service_load_state",
        "legacy_timer_load_state",
        "listed_worktrees_count",
        "machine",
        "maintenance_task_id",
        "mutation_executor_receipt_hash",
        "managed_version_marker_count",
        "manifest_candidate_count",
        "model_credentials_used",
        "merge_action",
        "mergeable",
        "mergeable_state",
        "memory_events_existing",
        "memory_events_written",
        "memory_database_candidate_count",
        "missing_file",
        "missing_dependency_module",
        "mode",
        "model_credentials_removed_from_smoke",
        "mutation_mode",
        "mutation_performed",
        "mutation_started",
        "durable_handoff_status",
        "network_disabled",
        "network_provider_enabled",
        "needs_operator_notification",
        "next_retry_at",
        "next_action",
        "next_operator_action",
        "node_identity_status",
        "operation_id",
        "open_issues_count",
        "open_pull_requests_count",
        "os_identity_status",
        "orient_status",
        "other_candidate_count",
        "boot_id_unchanged",
        "brother_status",
        "cast_status",
        "chromium_status",
        "pilot_mode",
        "pilot_summary_schema",
        "mpv_status",
        "ports_disabled",
        "ports_enabled",
        "post_push_pr_metadata_source",
        "pr_number",
        "pr_metadata_source",
        "pr_state",
        "pr_title",
        "pr_url",
        "payload_hash",
        "publish_override_hash",
        "private_memory_db_configured",
        "private_evidence_exposed",
        "private_memory_db_openable",
        "private_memory_heartbeat_ok",
        "private_memory_integrity_ok",
        "private_memory_schema_present",
        "private_memory_status",
        "private_memory_writable_when_requested",
        "private_memory_write_requested",
        "private_report_sha256",
        "project_handoff_candidate_count",
        "private_workspace",
        "package_status",
        "packages_added_count",
        "packages_preexisting_count",
        "packages_required_count",
        "physical_audio_status",
        "physical_video_status",
        "pipewire_status",
        "pointer_status",
        "profile_backup_item_count",
        "profile_backup_private",
        "profile_backup_status",
        "project_id",
        "project_state_existing",
        "project_state_written",
        "pre_push_pr_changed_files_count",
        "pre_push_pr_file_count",
        "public_safe",
        "protected_worktrees_count",
        "protected_copy_verified",
        "protected_changed_file",
        "protected_changed_files_count",
        "pushed_head_sha",
        "public_safe_report_ok",
        "quality_score",
        "quality_threshold",
        "pull_request",
        "recovery_packet",
        "python_version",
        "python_parse_status",
        "reason",
        "recovery_artifact_status",
        "recovery_ref_status",
        "recovery_restore_status",
        "recovery_stash_status",
        "recovery_snapshot_status",
        "reset_status",
        "replay_status",
        "removed_worktrees_count",
        "report_drawings",
        "report_mode",
        "report_private_paths",
        "report_quantities",
        "review_table_count",
        "root_readable_count",
        "root_unreadable_count",
        "runtime_smoke_check_count",
        "runtime_smoke_decision",
        "runtime_smoke_stable_reason",
        "runtime_private_action",
        "semantic_record_count",
        "ram_bytes",
        "repository",
        "registry_refresh",
        "reboot_guard_status",
        "reboot_performed",
        "refresh_count",
        "rollback_status",
        "rollback_applied",
        "rollback_available",
        "rollback_ready",
        "room_area_row_count",
        "row_count",
        "run_id",
        "runtime_state",
        "runtime_state_bootstrap_executed",
        "runtime_state_bootstrap_registered",
        "runtime_state_prepared",
        "runner_root_exists",
        "runner_vnext_mode_written",
        "runner_vnext_mode",
        "runner_vnext_mode_off",
        "runner_vnext_mode_prepare_allowed",
        "runner_status",
        "scanned_entry_count",
        "selected_root_count",
        "selected_source_count",
        "services_disabled",
        "services_enabled",
        "sqlite_history_count",
        "sqlite_metadata_count",
        "sqlite_state_count",
        "ssh_status",
        "shortlist_row_count",
        "skipped_worktrees_count",
        "source_issue",
        "source_issue_number",
        "source_sha",
        "source_bytes",
        "source_identity",
        "source_pack_error_count",
        "source_pack_id",
        "source_pack_warning_count",
        "source_sha256",
        "source_blob",
        "source_version_marker",
        "source_token_count",
        "sourcepack_note",
        "retry_at",
        "schema",
        "status",
        "status_token",
        "ciphertext_sha256_match",
        "plaintext_zip_sha256_match",
        "result_certificate_der_sha256_match",
        "asset_count",
        "encrypted_result_cms_bytes",
        "encrypted_result_cms_sha256",
        "serve_private",
        "verification_status",
        "verdict",
        "cleanup_status",
        "status_count_approved",
        "status_count_needs_review",
        "step",
        "stable_reason",
        "state_root_ready",
        "stale_after_count",
        "stale_before_count",
        "success_criteria",
        "synthetic_corpus_status",
        "live_private_ingestion",
        "loop_state",
        "symlink_count",
        "symlink_traversal",
        "synthetic_graph_edge_count",
        "synthetic_graph_node_count",
        "synthetic_smoke_timeout_seconds",
        "system",
        "systemd_mutation_performed",
        "system_failed_unit_count",
        "target_project",
        "target",
        "task_id",
        "target_project_route",
        "target_repository",
        "test_summary",
        "tool_codex",
        "tool_gh",
        "tool_git",
        "tool_python3",
        "tracked_files_match_allowlist",
        "truncated_root_count",
        "truncation_evidence",
        "target_branch",
        "target_head_sha",
        "unexpected_untracked_files",
        "unexpected_untracked_files_count",
        "new_pr_changed_files_count",
        "post_push_pr_changed_files_count",
        "validated_publish_files",
        "validated_publish_files_count",
        "overlay_file",
        "overlay_bytes",
        "overlay_sha256",
        "focused_tests_passed",
        "parent_sha",
        "publication",
        "push_completed",
        "verified_base_branch",
        "verified_base_sha",
        "existing_pr_base_sha",
        "validation_base_ref",
        "validation_base_sha",
        "validation_allowed_file",
        "validation_allowed_files_count",
        "validation_changed_file",
        "validation_changed_files_count",
        "validation_checkout_head_sha",
        "validation_command_index",
        "validation_command_text",
        "validation_error_summary",
        "validation_failure_phase",
        "validation_final_status",
        "validation_failing_node",
        "validation_initial_status",
        "validation_output_tail",
        "version",
        "validation_profile",
        "validation_state",
        "validation_receipt_issue",
        "validation_pytest_totals",
        "vaapi_status",
        "video_route_present",
        "validation_pytest_version",
        "validation_real_writable_git_worktree",
        "wall_area_row_count",
        "warning_count",
        "watchdog_critical_count",
        "watchdog_status",
        "watchdog_warning_count",
        "worktree",
        "worktree_id",
        "worktree_ids",
        "worktree_root",
        "user_failed_unit_count",
        "preflight_schema",
        "report_mode",
        "read_only",
        "mutation_performed",
        "public_safe",
        "runner_mode",
        "checkout_github_equal",
        "legacy_service_state",
        "legacy_timer_state",
        "legacy_timer_enabled_state",
        "rollback_available",
        "ledger_file_backed",
        "lease_file_backed",
        "distinct_ledger_lease_stores",
        "reopen_ready",
        "unresolved_started_count",
        "active_lease_count",
        "stale_lease_count",
        "fence_count",
        "ledger_event_count",
        "attestation_status",
        "attestation_fresh",
        "route_inventory_count",
        "route_inventory_digest",
        "route_inventory_ready",
        "unmapped_route_count",
        "private_snapshot_written",
        "attestation_generation",
        "terminal_status",
        "canary_replayed",
        "canary_execution_started",
        "canary_lease_released",
    }
)
RUNNER_MEMORY_DB_ENV = "SKELETON_RUNNER_MEMORY_DB"
RUNNER_MEMORY_LEDGER_ENV = "SKELETON_RUNNER_MEMORY_LEDGER"
RUNNER_MEMORY_DIR_ENV = "SKELETON_RUNNER_MEMORY_DIR"
RUNNER_MEMORY_WARNING = "Memory warning: Runner memory write failed."
_PUBLIC_GITHUB_PR_URL_RE = re.compile(
    r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/[1-9]\d*/?$"
)
_SAFE_CHANGED_FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/@+-]*$")
_PYTEST_SUMMARY_LINE_RE = re.compile(
    r"(?i)\b(?:\d+\s+(?:passed|failed|skipped|xfailed|xpassed|error|errors|warnings?)"
    r"|no tests ran|failed|passed)\b"
)
_SAFE_CODEX_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,80}$")
_TASK_FENCE_OPEN_LINE_RE = re.compile(r"^[ \t]*```task[ \t]*$")
_FENCE_CLOSE_LINE_RE = re.compile(r"^[ \t]*```[ \t]*$")
_AUFMASS_PRIVATE_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,80}$")


@dataclass(frozen=True)
class RunnerLane:
    name: str


@dataclass(frozen=True)
class CodexTaskResult:
    status: str
    marker: str | None = None


DEFAULT_RUNNER_LANE = RunnerLane("default")
ALLOWED_RUNNER_LANES = frozenset(RUNNER_LANE_LABELS)


def load_runner_project_tree() -> dict[str, Any]:
    return load_project_tree(PROJECT_TREE_PATH)


def allowed_target_repositories() -> frozenset[str]:
    project_tree = load_runner_project_tree()
    return frozenset(
        project["repo"]
        for project in project_tree["projects"].values()
        if project["public"] is True
    )


ALLOWED_TARGET_REPOSITORIES = allowed_target_repositories()


def allowed_target_projects() -> frozenset[str]:
    project_tree = load_runner_project_tree()
    return frozenset(
        project_id
        for project_id, project in project_tree["projects"].items()
        if project["public"] is True
    )


ALLOWED_TARGET_PROJECTS = allowed_target_projects()
TARGET_REPOSITORY_METADATA_FIELDS = (
    "Target Repository",
    "Target repository",
    "Selected Repository",
    "Repo",
)


@dataclass(frozen=True)
class RunnerTask:
    content: str
    lane: RunnerLane = DEFAULT_RUNNER_LANE
    has_lane_metadata: bool = False
    target_project: str = "skeleton"
    has_target_project_metadata: bool = False
    target_repository: str = QUEUE_REPOSITORY
    has_target_repository_metadata: bool = False
    base: str | None = None
    base_sha: str | None = None
    dependencies: tuple["RunnerDependency", ...] = ()


@dataclass(frozen=True)
class RunnerIssueDependency:
    number: int


@dataclass(frozen=True)
class RunnerPrDependency:
    number: int
    base: str
    base_sha: str
    head: str
    head_sha: str


RunnerDependency = RunnerIssueDependency | RunnerPrDependency


@dataclass(frozen=True)
class TelegramApprovedPrMergeRequest:
    pr_number: int
    approved_head_sha: str
    callback_digest: str
    action: str = TELEGRAM_APPROVED_PR_MERGE_ACTION


@dataclass(frozen=True)
class RouteAuthority:
    generic_references: frozenset[str]
    protected_references: frozenset[str]
    recovery_references: frozenset[str]


@dataclass(frozen=True)
class RouteAuthorityDecision:
    allowed: bool
    reason: str | None = None
    required_kind: str | None = None
    required_reference: str | None = None


@dataclass(frozen=True)
class RunnerModeDecision:
    mode: str | None
    reason: str | None = None


@dataclass(frozen=True)
class UniversalRunnerGateResult:
    receipt: RunnerShadowReceipt
    task: Any | None
    registry: RunnerExecutorRegistry | None


@dataclass(frozen=True)
class RegisteredProjectCheckout:
    target_project: str
    repo: str
    checkout_path_text: str
    checkout_path: Path
    status_lines: list[str]


@dataclass(frozen=True)
class RunnerMemoryConfig:
    db_path: Path
    ledger_path: Path


class RunnerPrivateMemoryConfigError(RuntimeError):
    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class PrBranchValidationRequest:
    repository: str
    pr_number: int
    expected_head_sha: str | None
    expected_base_sha: str
    profile: str
    allowed_files: frozenset[str]
    policy_receipt: str | None = None


@dataclass(frozen=True)
class ValidationPolicy:
    profile: str
    reason: str
    commands: tuple[tuple[str, ...], ...]
    receipt: str
    reuse_permitted: bool


@dataclass(frozen=True)
class ProducedPrValidationContinuation:
    repository: str
    pr_number: int
    pr_url: str
    head_sha: str
    base_sha: str
    base_ref: str
    head_ref: str
    idempotency_key: str
    created: bool
    issue_number: int | None = None


@dataclass(frozen=True)
class CodegenExistingPrWorktreeRequest:
    pr_number: int
    expected_head_sha: str
    expected_head_branch: str | None = None


POST_PUSH_PR_HEAD_PROPAGATION_MAX_ATTEMPTS = 4
POST_PUSH_PR_HEAD_PROPAGATION_BACKOFF_SECONDS = 1.0


@dataclass(frozen=True)
class PreflightPrRefreshRequest:
    pr_number: int
    expected_head_sha: str | None


@dataclass(frozen=True)
class PrMergeabilityInspectionRequest:
    repository: str
    pr_number: int
    expected_head_sha: str | None


@dataclass(frozen=True)
class IssueWorktreePublishInspectionRequest:
    repository: str
    source_issue: int
    expected_branch: str
    allowed_files: frozenset[str]
    pr_title: str
    base_branch: str = "main"
    base_sha: str | None = None
    draft_pr: bool = True
    target_project: str = "skeleton"
    worktree_root: Path | None = None
    target_project_route: bool = False
    source_repository: str = QUEUE_REPOSITORY
    recovery_worktree: str | None = None


@dataclass(frozen=True)
class IssueWorktreeCrossBranchExistingPrRequest:
    repository: str
    source_issue: int
    source_worktree_branch: str
    output_branch: str
    base_branch: str
    draft_pr: bool
    pr_number: int
    expected_pr_head_sha: str | None
    allowed_files: frozenset[str]
    override_hash: str


@dataclass(frozen=True)
class IssueWorktreeExistingPrPublishRequest:
    repository: str
    source_issue: int
    expected_source_branch: str
    pr_number: int
    expected_pr_head_sha: str
    expected_pr_head_branch: str
    allowed_files: frozenset[str]


@dataclass(frozen=True)
class RegisteredWorktreeOverlayPacket:
    packet_id: str
    source_issue: int
    source_branch: str
    pr_number: int
    target_branch: str
    target_head_sha: str
    allowed_files: tuple[str, ...]


@dataclass(frozen=True)
class RegisteredWorktreeOverlayRequest:
    packet: RegisteredWorktreeOverlayPacket
    operator_approval: str


@dataclass(frozen=True)
class RegisteredWorktreeOverlaySourceSpec:
    path: str
    blob_sha: str | None = None


@dataclass(frozen=True)
class ContainerValidationWorktreePublishRequest:
    repository: str
    source_issue: int
    expected_source_branch: str
    base_branch: str
    output_branch: str
    draft_pr: bool
    operator_approval: str


@dataclass(frozen=True)
class CodegenDirtyContinuationGate:
    repository: str
    source_repository: str
    issue_number: int
    expected_branch: str
    allowed_files: frozenset[str]
    retry_decision: str


@dataclass(frozen=True)
class IssueWorktreePublishExistingPrLookup:
    pr_url: str | None
    reason: str
    pr_state: dict[str, Any] | None = None


@dataclass(frozen=True)
class StaleCleanSkeletonWorktreeQuarantineRequest:
    worktree_ids: tuple[str, ...]
    protected_ids: frozenset[str]


@dataclass(frozen=True)
class RunnerQueueReplenisherCandidate:
    issue: dict[str, Any]
    number: int
    intent_key: str
    allowed_files: frozenset[str]
    dependencies: frozenset[int]
    dependencies_valid: bool = True


@dataclass(frozen=True)
class AufmassPrivateAutomationRequest:
    source_pack_id: str
    mode: str = "dry-run"
    run_id: str | None = None


@dataclass(frozen=True)
class AufmassPrivateRegistryEntry:
    source_pack_id: str
    manifest_path: Path
    artifact_map_path: Path
    output_root: Path
    run_id: str


def truncate_comment(body: str, *, limit: int = MAX_COMMENT_LENGTH) -> str:
    if len(body) <= limit:
        return body
    suffix = "\n\n[Runner output truncated.]"
    return body[: limit - len(suffix)] + suffix


def cleanup_runtime_artifacts(workdir: str | Path, *, strict: bool = False) -> None:
    root = Path(workdir)
    for relative_path in RUNTIME_ARTIFACTS:
        artifact = root / relative_path
        if artifact.is_dir():
            shutil.rmtree(artifact, ignore_errors=not strict)
        elif artifact.exists():
            artifact.unlink(missing_ok=True)


_RUN_COMMAND_ENV_OVERRIDE: ContextVar[Mapping[str, str] | None] = ContextVar(
    "_RUN_COMMAND_ENV_OVERRIDE",
    default=None,
)


def run_command(
    args: list[str],
    cwd: str | Path | None = None,
    *,
    timeout: int | None = None,
    input: str | None = None,
    observe_process_spawn: bool = False,
) -> tuple[int, str]:
    run_kwargs: dict[str, Any] = {
        "cwd": str(cwd) if cwd is not None else None,
        "check": False,
        "capture_output": True,
        "text": True,
        "timeout": timeout,
    }
    if timeout is None and observe_process_spawn and args[:2] == ["codex", "exec"]:
        run_kwargs["timeout"] = RUNNER_CODEX_PRIMARY_CODEGEN_TIMEOUT_SECONDS
    if input is not None:
        run_kwargs["input"] = input
    environment = _RUN_COMMAND_ENV_OVERRIDE.get()
    if environment is not None:
        run_kwargs["env"] = dict(environment)

    command = args
    trace_path: Path | None = None
    provider_started_at_epoch: float | None = None
    diagnostic_breadcrumb: str | None = None
    if observe_process_spawn:
        if shutil.which("strace") is None:
            diagnostic_breadcrumb = "tracer_unavailable"
        else:
            try:
                trace_parent = Path(cwd) if cwd is not None else ROOT
                with tempfile.NamedTemporaryFile(prefix=".runner-codegen-trace-", suffix=".log", dir=trace_parent, delete=False) as trace_file:
                    trace_path = Path(trace_file.name)
                provider_started_at_epoch = time.time()
                command = build_spawn_trace_command(args, trace_path=trace_path)
            except OSError:
                trace_path = None
                provider_started_at_epoch = None
                diagnostic_breadcrumb = "trace_setup_failed_closed"
    try:
        result = subprocess.run(command, **run_kwargs)
        combined_output = result.stdout + result.stderr
        if trace_path is not None and provider_started_at_epoch is not None:
            try:
                trace_text = trace_path.read_text(encoding="utf-8", errors="replace")
                evidence = parse_first_denied_filesystem_event(trace_text, provider_started_at_epoch=provider_started_at_epoch, executable=args[0] if args else "unknown")
            except OSError:
                diagnostic_breadcrumb = "trace_read_failed_closed"
            else:
                if evidence is not None:
                    combined_output += "\nRUNNER_PROCESS_DIAGNOSTIC=" + json.dumps(evidence.as_public_dict(), sort_keys=True, separators=(",", ":")) + "\n"
                else:
                    diagnostic_breadcrumb = "completed_no_target_event"
        if diagnostic_breadcrumb is not None:
            combined_output += "\nRUNNER_PROCESS_DIAGNOSTIC_CAPTURE=" + diagnostic_breadcrumb + "\n"
        return result.returncode, combined_output
    finally:
        if trace_path is not None:
            try:
                trace_path.unlink(missing_ok=True)
            except OSError:
                pass


def _validation_command_environment(
    environment: Mapping[str, str] | None = None,
    *,
    pytest_temp_root: Path | None = None,
) -> dict[str, str]:
    source = os.environ if environment is None else environment
    filtered = sanitize_validation_child_environment(source)
    if pytest_temp_root is not None:
        temp_root = str(pytest_temp_root)
        filtered.update(
            {
                "TMPDIR": temp_root,
                "TEMP": temp_root,
                "TMP": temp_root,
                "PYTEST_DEBUG_TEMPROOT": temp_root,
            }
        )
    return filtered


def _validation_command_uses_pytest(args: list[str]) -> bool:
    return args[:3] == ["python3", "-m", "pytest"] or (
        bool(args) and Path(args[0]).name == "pytest"
    )


def _validation_pytest_temp_parent(cwd_path: Path) -> Path:
    candidates = [
        Path(tempfile.gettempdir()),
        Path("/tmp"),
    ]
    if isinstance(tempfile.tempdir, str) and tempfile.tempdir:
        candidates.append(Path(tempfile.tempdir))
    for candidate in candidates:
        candidate_path = candidate.resolve(strict=False)
        if candidate_path.is_relative_to(cwd_path):
            continue
        if candidate_path.is_dir() and os.access(candidate_path, os.W_OK):
            return candidate_path
    raise FileNotFoundError("no external pytest validation temp parent is available")


def _create_validation_pytest_temp_root(cwd: str | Path) -> Path:
    cwd_path = Path(cwd)
    temp_parent = _validation_pytest_temp_parent(cwd_path.resolve(strict=False))
    return Path(
        tempfile.mkdtemp(
            prefix=".runner-validation-pytest-",
            dir=temp_parent,
        )
    )


def _remove_validation_pytest_temp_root(path: Path) -> None:
    cleanup_parent_candidates = [Path(tempfile.gettempdir()), Path("/tmp")]
    if isinstance(tempfile.tempdir, str) and tempfile.tempdir:
        cleanup_parent_candidates.append(Path(tempfile.tempdir))
    allowed_parents = {
        candidate.resolve(strict=False)
        for candidate in cleanup_parent_candidates
        if candidate.is_dir()
    }
    try:
        stat_result = path.stat(follow_symlinks=False)
        resolved_parent = path.parent.resolve(strict=True)
    except OSError as exc:
        raise RuntimeError("validation_temp_cleanup_unsafe") from exc
    if (
        path.is_symlink()
        or not stat.S_ISDIR(stat_result.st_mode)
        or stat_result.st_uid != os.getuid()
        or resolved_parent not in allowed_parents
        or not path.name.startswith(".runner-validation-pytest-")
    ):
        raise RuntimeError("validation_temp_cleanup_unsafe")

    for current_root, dir_names, file_names in os.walk(path, topdown=True, followlinks=False):
        current = Path(current_root)
        try:
            current_stat = current.stat(follow_symlinks=False)
        except OSError as exc:
            raise RuntimeError("validation_temp_cleanup_unsafe") from exc
        if current_stat.st_uid != os.getuid() or not stat.S_ISDIR(current_stat.st_mode):
            raise RuntimeError("validation_temp_cleanup_unsafe")
        os.chmod(current, stat.S_IRWXU, follow_symlinks=False)
        for name in (*dir_names, *file_names):
            child = current / name
            try:
                child_stat = child.stat(follow_symlinks=False)
            except OSError as exc:
                raise RuntimeError("validation_temp_cleanup_unsafe") from exc
            if child_stat.st_uid != os.getuid():
                raise RuntimeError("validation_temp_cleanup_unsafe")
            if stat.S_ISDIR(child_stat.st_mode) and not stat.S_ISLNK(child_stat.st_mode):
                os.chmod(child, stat.S_IRWXU, follow_symlinks=False)
    shutil.rmtree(path)


def _run_validation_profile_command(
    args: list[str],
    cwd: str | Path,
) -> tuple[int, str]:
    pytest_temp_root: Path | None = None
    if _validation_command_uses_pytest(args):
        pytest_temp_root = _create_validation_pytest_temp_root(cwd)
    token = _RUN_COMMAND_ENV_OVERRIDE.set(
        _validation_command_environment(pytest_temp_root=pytest_temp_root)
    )
    result: tuple[int, str] | None = None
    run_error: Exception | None = None
    try:
        result = run_command(args, cwd=cwd)
    except Exception as exc:
        run_error = exc
    finally:
        _RUN_COMMAND_ENV_OVERRIDE.reset(token)

    cleanup_error: Exception | None = None
    if pytest_temp_root is not None:
        try:
            _remove_validation_pytest_temp_root(pytest_temp_root)
        except (OSError, RuntimeError) as exc:
            cleanup_error = exc

    if run_error is not None:
        if cleanup_error is not None:
            run_error.add_note("validation_temp_cleanup_failed")
        raise run_error
    assert result is not None
    if cleanup_error is not None:
        if result[0] != 0:
            return (
                result[0],
                result[1] + "\nRUNNER_VALIDATION_TEMP_CLEANUP=failed_preserved_primary_result\n",
            )
        raise RuntimeError("validation_temp_cleanup_failed") from cleanup_error
    return result


def _run_finalization_validation_command(
    args: list[str],
    cwd: str | Path,
) -> tuple[int, str]:
    return _run_validation_profile_command(args, cwd=cwd)


def _codegen_bookkeeping_root() -> Path:
    configured = os.environ.get(CODEGEN_BOOKKEEPING_ROOT_ENV)
    if configured is not None and configured.strip():
        root = Path(configured.strip()).expanduser()
        if not root.is_absolute():
            raise RuntimeError("codegen_manifest_root_not_absolute")
        return root
    return Path(tempfile.gettempdir()) / "skeleton-runner-codegen-state"


def _ensure_private_runner_dir(path: Path) -> None:
    if path.exists() or path.is_symlink():
        try:
            stat_result = path.stat(follow_symlinks=False)
        except OSError as exc:
            raise RuntimeError("codegen_manifest_target_unsafe") from exc
        if stat.S_ISLNK(stat_result.st_mode) or not stat.S_ISDIR(stat_result.st_mode):
            raise RuntimeError("codegen_manifest_target_unsafe")
        if stat_result.st_uid != os.getuid():
            raise RuntimeError("codegen_manifest_target_unsafe")
        if stat_result.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise RuntimeError("codegen_manifest_target_unsafe")
        if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            raise RuntimeError("codegen_manifest_target_not_writable")
        return
    path.mkdir(parents=True, mode=stat.S_IRWXU)
    os.chmod(path, stat.S_IRWXU)


def _codegen_bookkeeping_dir(workdir: str | Path) -> Path:
    root = _codegen_bookkeeping_root()
    _ensure_private_runner_dir(root)
    workdir_text = str(Path(workdir).resolve(strict=False))
    digest = hashlib.sha256(workdir_text.encode("utf-8")).hexdigest()[:32]
    state_dir = root / f"worktree-{digest}"
    _ensure_private_runner_dir(state_dir)
    for child_name in ("home", "tmp", "xdg-cache", "xdg-state", "xdg-config"):
        _ensure_private_runner_dir(state_dir / child_name)
    return state_dir


def _write_codegen_manifest(state_dir: Path, workdir: str | Path) -> None:
    manifest_path = state_dir / "manifest.json"
    if manifest_path.exists() or manifest_path.is_symlink():
        try:
            stat_result = manifest_path.stat(follow_symlinks=False)
        except OSError as exc:
            raise RuntimeError("codegen_manifest_target_unsafe") from exc
        if stat.S_ISLNK(stat_result.st_mode) or not stat.S_ISREG(stat_result.st_mode):
            raise RuntimeError("codegen_manifest_target_unsafe")
        if stat_result.st_uid != os.getuid():
            raise RuntimeError("codegen_manifest_target_unsafe")
        if stat_result.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise RuntimeError("codegen_manifest_target_unsafe")
    payload = {
        "schema": "skeleton.runner_codegen_manifest.v1",
        "workdir_hash": hashlib.sha256(
            str(Path(workdir).resolve(strict=False)).encode("utf-8")
        ).hexdigest(),
    }
    temp_path = state_dir / ".manifest.tmp"
    temp_path.write_text(
        json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    os.chmod(temp_path, stat.S_IRUSR | stat.S_IWUSR)
    os.replace(temp_path, manifest_path)
    os.chmod(manifest_path, stat.S_IRUSR | stat.S_IWUSR)
    read_back = json.loads(manifest_path.read_text(encoding="utf-8"))
    if read_back != payload:
        raise RuntimeError("codegen_manifest_roundtrip_failed")


def _codegen_environment_with_bookkeeping(
    environment: Mapping[str, str], state_dir: Path
) -> dict[str, str]:
    updated = dict(environment)
    updated["HOME"] = str(state_dir / "home")
    updated["TMPDIR"] = str(state_dir / "tmp")
    updated["TEMP"] = str(state_dir / "tmp")
    updated["TMP"] = str(state_dir / "tmp")
    updated["XDG_CACHE_HOME"] = str(state_dir / "xdg-cache")
    updated["XDG_STATE_HOME"] = str(state_dir / "xdg-state")
    updated["XDG_CONFIG_HOME"] = str(state_dir / "xdg-config")
    return updated


def _codegen_manifest_blocked_output(reason_code: str) -> str:
    return (
        "RESULT: BLOCKED\n"
        + json.dumps(
            {
                "schema": "skeleton.runner_codegen_manifest.block.v1",
                "status": "BLOCKED",
                "reason_codes": [reason_code],
            },
            sort_keys=True,
        )
    )


def worktree_root() -> Path:
    configured_root = os.environ.get("SKELETON_WORKTREE_ROOT")
    if configured_root:
        return Path(configured_root).expanduser()
    return DEFAULT_WORKTREE_ROOT


def issue_worktree_path(issue_number: int) -> Path:
    return worktree_root() / f"issue-{issue_number}"


def _source_issue_slug(issue_number: int, source_repository: str = QUEUE_REPOSITORY) -> str:
    if source_repository == QUEUE_REPOSITORY:
        return f"issue-{issue_number}"
    repository_slug = re.sub(r"[^A-Za-z0-9._-]+", "-", source_repository).strip("-")
    return f"issue-{repository_slug}-{issue_number}"


def target_repository_worktree_root(target_repository: str) -> Path:
    project = _project_for_target_repository(target_repository)
    if target_repository == QUEUE_REPOSITORY:
        return worktree_root()
    return _validated_registered_target_path(
        target_repository, "worktree_root", project["worktree_root"]
    )


def target_repository_checkout_path(target_repository: str) -> Path:
    project = _project_for_target_repository(target_repository)
    return _validated_registered_target_path(
        target_repository, "checkout_path", project["checkout_path"]
    )


def _project_for_target_repository(target_repository: str) -> dict[str, Any]:
    project_tree = load_runner_project_tree()
    projects = project_tree.get("projects")
    if isinstance(projects, dict):
        for project in projects.values():
            if isinstance(project, dict) and project.get("repo") == target_repository:
                if project.get("public") is not True:
                    break
                return project
    allowed = ", ".join(f"`{repo}`" for repo in sorted(ALLOWED_TARGET_REPOSITORIES))
    raise ValueError(
        f"Target repository `{target_repository}` is not allowlisted. Use {allowed}."
    )


def _path_is_under_allowed_target_base(path: Path) -> bool:
    resolved_path = path.resolve(strict=False)
    for base in RUNNER_ALLOWED_TARGET_PATH_BASES:
        try:
            resolved_path.relative_to(base.resolve(strict=False))
        except ValueError:
            continue
        return True
    return False


def _path_is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(parent.resolve(strict=False))
    except ValueError:
        return False
    return True


def _path_is_runner_managed_scratch(path: Path) -> bool:
    try:
        relative = path.resolve(strict=False).relative_to(ROOT.resolve(strict=False))
    except ValueError:
        return False
    return any(part.startswith(".runner-codex-state-") for part in relative.parts)


def _path_is_inside_public_repo_boundary(path: Path) -> bool:
    resolved = path.resolve(strict=False)
    if resolved == ROOT:
        return True
    if not _path_is_relative_to(resolved, ROOT):
        return False
    return not _path_is_runner_managed_scratch(resolved)


def _validated_registered_target_path(
    target_repository: str, field: str, raw_path: object
) -> Path:
    path_text = str(raw_path)
    path = Path(path_text).expanduser()
    if not path.is_absolute():
        raise ValueError(
            f"Registered {field} for `{target_repository}` must be absolute: {path_text}"
        )
    if any(part == ".." for part in path.parts):
        raise ValueError(
            f"Registered {field} for `{target_repository}` contains traversal: {path_text}"
        )
    if not _path_is_under_allowed_target_base(path):
        allowed = ", ".join(str(base) for base in RUNNER_ALLOWED_TARGET_PATH_BASES)
        raise ValueError(
            f"Registered {field} for `{target_repository}` is outside allowed Runner bases "
            f"({allowed}): {path_text}"
        )
    return path


def verify_target_repository_checkout(target_repository: str) -> str | None:
    try:
        target_repository_worktree_root(target_repository)
        checkout_path = target_repository_checkout_path(target_repository)
    except ValueError:
        return (
            "Target repository route is invalid:\n```\n"
            f"target_repository={target_repository}\n"
            f"reason=registered_target_path_invalid\n"
            "```"
        )
    status_lines = [f"target_repository={target_repository}"]
    if not checkout_path.exists():
        return "Target repository checkout is unavailable:\n```\n" + "\n".join(
            [*status_lines, "reason=checkout_path_missing"]
        ) + "\n```"
    if not (checkout_path / ".git").exists():
        return "Target repository checkout is unavailable:\n```\n" + "\n".join(
            [*status_lines, "reason=checkout_git_missing"]
        ) + "\n```"
    return None


def target_repository_issue_worktree_path(
    target_repository: str,
    issue_number: int,
    source_repository: str = QUEUE_REPOSITORY,
) -> Path:
    return target_repository_worktree_root(target_repository) / _source_issue_slug(
        issue_number, source_repository
    )


def ensure_safe_target_repository_worktree_path(
    target_repository: str, path: str | Path
) -> Path:
    root = target_repository_worktree_root(target_repository).resolve()
    candidate = Path(path).expanduser().resolve()
    if candidate == root:
        raise ValueError(f"Refusing to use worktree root as issue worktree: {candidate}")
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            f"Refusing worktree path outside configured root {root}: {candidate}"
        ) from exc
    return candidate


def ensure_safe_worktree_path(path: str | Path) -> Path:
    return ensure_safe_target_repository_worktree_path(QUEUE_REPOSITORY, path)


def issue_branch(issue_number: int, source_repository: str = QUEUE_REPOSITORY) -> str:
    if source_repository == QUEUE_REPOSITORY:
        return f"runner/issue-{issue_number}"
    repository_slug = re.sub(r"[^A-Za-z0-9._-]+", "-", source_repository).strip("-")
    return f"runner/{repository_slug}-issue-{issue_number}"


def format_command_output(command: list[str], output: str) -> str:
    return f"$ {' '.join(command)}\n{output}"


def prepare_issue_worktree(
    issue_number: int,
    coordinator_workdir: str | Path,
    *,
    continuation_gate: CodegenDirtyContinuationGate | None = None,
) -> tuple[int, str, Path]:
    path = ensure_safe_worktree_path(issue_worktree_path(issue_number))
    return prepare_git_issue_worktree(
        issue_number,
        coordinator_workdir,
        path,
        continuation_gate=continuation_gate,
    )


def prepare_target_repository_issue_worktree(
    target_repository: str,
    issue_number: int,
    *,
    source_repository: str = QUEUE_REPOSITORY,
    base: str | None = None,
    base_sha: str | None = None,
    continuation_gate: CodegenDirtyContinuationGate | None = None,
) -> tuple[int, str, Path]:
    try:
        path = ensure_safe_target_repository_worktree_path(
            target_repository,
            target_repository_issue_worktree_path(
                target_repository,
                issue_number,
                source_repository,
            ),
        )
        checkout_path = target_repository_checkout_path(target_repository)
    except ValueError as exc:
        return 1, str(exc), Path(".")
    checkout_block_reason = verify_target_repository_checkout(target_repository)
    if checkout_block_reason is not None:
        return 1, checkout_block_reason, path
    return prepare_git_issue_worktree(
        issue_number,
        checkout_path,
        path,
        target_repository=target_repository,
        source_repository=source_repository,
        base=base,
        base_sha=base_sha,
        continuation_gate=continuation_gate,
    )


def _normalize_optional_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _task_base_metadata(issue_body: str) -> tuple[str | None, str | None]:
    task_fields = _shadow_task_block_mapping(issue_body)
    base = _normalize_optional_text(
        _shadow_field(issue_body, task_fields, "Base", "base")
    )
    base_sha = _normalize_optional_text(
        _shadow_field(issue_body, task_fields, "Base SHA", "base_sha")
    )
    return base, base_sha.lower() if base_sha is not None else None


def _safe_target_base_branch_name(base: str) -> bool:
    if (
        not base
        or base != base.strip()
        or base.startswith(("-", "/", "."))
        or base.endswith(("/", ".", ".lock"))
        or ".." in base
        or "//" in base
        or "@{" in base
        or "\\" in base
        or ":" in base
        or base in {"HEAD", "FETCH_HEAD", "ORIG_HEAD"}
        or base.startswith(("refs/", "origin/", "remotes/", "tags/"))
        or base.endswith("^{}")
        or _SAFE_TARGET_BASE_BRANCH_RE.fullmatch(base) is None
    ):
        return False
    return all(
        part not in {"", ".", "..", "refs", "heads", "tags"}
        and not part.startswith(".")
        and not part.endswith(".lock")
        for part in base.split("/")
    )


def _target_base_validation_failure(base: str | None, base_sha: str | None) -> str | None:
    if base is None:
        return None
    if not _safe_target_base_branch_name(base):
        return "unsafe_base"
    if base != "main" and (base_sha is None or _HEAD_SHA_RE.fullmatch(base_sha) is None):
        return "missing_or_invalid_base_sha"
    if base_sha is not None and _HEAD_SHA_RE.fullmatch(base_sha) is None:
        return "invalid_base_sha"
    return None


def _format_base_preparation_failure(reason: str, base: str | None = None) -> str:
    lines = ["Target issue worktree base validation failed.", f"reason={reason}"]
    if base is not None:
        lines.append(f"base={base}")
    return "\n".join(lines)


def _fetch_and_verify_target_base(
    *,
    cwd: str | Path,
    base: str,
    base_sha: str | None,
    outputs: list[str],
) -> tuple[int, str | None]:
    remote_ref = f"refs/heads/{base}"
    tracking_ref = f"refs/remotes/origin/{base}"
    fetch_refspec = f"{remote_ref}:{tracking_ref}"
    fetch_command = ["git", "fetch", "origin", fetch_refspec]
    code, output = run_command(fetch_command, cwd=cwd)
    outputs.append(format_command_output(fetch_command, output))
    if code != 0:
        return code, "fetch_base_failed"

    rev_parse_command = ["git", "rev-parse", tracking_ref]
    code, output = run_command(rev_parse_command, cwd=cwd)
    outputs.append(format_command_output(rev_parse_command, output))
    fetched_sha = output.strip().lower()
    if code != 0 or _HEAD_SHA_RE.fullmatch(fetched_sha) is None:
        return code or 1, "missing_remote_base"
    if base_sha is not None and fetched_sha != base_sha:
        return 1, "base_sha_mismatch"
    return 0, fetched_sha


def _is_approved_runner_codex_metadata_untracked_path(path: str) -> bool:
    if path == ".codex" or path.startswith(".codex/"):
        return True
    if re.fullmatch(r"\.runner-codegen-trace-[A-Za-z0-9_-]+\.log", path):
        return True
    first_part, separator, _rest = path.partition("/")
    return bool(separator) and re.fullmatch(
        r"\.runner-codex-state-[A-Za-z0-9_-]+", first_part
    ) is not None


def _git_name_lines(command: list[str], cwd: Path) -> tuple[int, list[str], str]:
    code, output = run_command(command, cwd=cwd)
    return code, [line.strip() for line in output.splitlines() if line.strip()], output


def _retained_dirty_continuation_gate_failure(
    *,
    issue_number: int,
    source_repository: str,
    target_repository: str | None,
    path: Path,
    branch: str,
    gate: CodegenDirtyContinuationGate | None,
) -> str | None:
    if gate is None:
        return "missing_explicit_retry_changed_condition_or_override"
    repository = target_repository or QUEUE_REPOSITORY
    if gate.issue_number != issue_number:
        return "retained_dirty_issue_mismatch"
    if gate.source_repository != source_repository:
        return "retained_dirty_source_repository_mismatch"
    if gate.repository != repository:
        return "retained_dirty_repository_mismatch"
    if gate.expected_branch != branch:
        return "retained_dirty_expected_branch_mismatch"
    if path.name != _source_issue_slug(issue_number, source_repository):
        return "retained_dirty_worktree_issue_mismatch"
    if not gate.allowed_files:
        return "retained_dirty_allowed_files_missing"
    if not all(_safe_changed_file(file_name) for file_name in gate.allowed_files):
        return "retained_dirty_allowed_file_path_unsafe"

    changed_files: set[str] = set()
    for command in (
        ["git", "diff", "--name-only"],
        ["git", "diff", "--cached", "--name-only"],
    ):
        code, files, _output = _git_name_lines(command, path)
        if code != 0:
            return "retained_dirty_changed_file_discovery_failed"
        changed_files.update(files)
    if not all(_safe_changed_file(file_name) for file_name in changed_files):
        return "retained_dirty_changed_file_path_unsafe"
    if not changed_files <= set(gate.allowed_files):
        return "retained_dirty_changed_files_outside_allowlist"

    code, untracked_files, _output = _git_name_lines(
        ["git", "ls-files", "--others", "--exclude-standard"],
        path,
    )
    if code != 0:
        return "retained_dirty_untracked_file_discovery_failed"
    if not all(
        _safe_changed_file(file_name)
        or _is_approved_runner_codex_metadata_untracked_path(file_name)
        for file_name in untracked_files
    ):
        return "retained_dirty_untracked_file_path_unsafe"
    retained_untracked = [
        file_name
        for file_name in untracked_files
        if not _is_approved_runner_codex_metadata_untracked_path(file_name)
    ]
    if not set(retained_untracked) <= set(gate.allowed_files):
        return "retained_dirty_unexpected_untracked_files"
    for file_name in retained_untracked:
        candidate = path / file_name
        if not _path_is_relative_to(candidate, path):
            return "retained_dirty_untracked_file_path_escape"
        try:
            file_stat = candidate.lstat()
        except OSError:
            return "retained_dirty_untracked_file_stat_failed"
        if stat.S_ISLNK(file_stat.st_mode) or not stat.S_ISREG(file_stat.st_mode):
            return "retained_dirty_untracked_file_not_regular"
    if not changed_files and not retained_untracked:
        return "retained_dirty_tracked_files_missing"
    return None


def _bounded_wrong_base_recovery_path(path: Path, verified_base_sha: str) -> Path:
    return path.parent / f"{path.name}-recovery-{verified_base_sha[:12]}"


def _git_diff_name_set(
    cwd: Path, *revisions: str, allowed_files: frozenset[str]
) -> tuple[int, set[str], str | None]:
    command = ["git", "diff", "--name-only", *revisions, "--"]
    code, output = run_command(command, cwd=cwd)
    if code != 0:
        return code, set(), "diff_name_discovery_failed"
    files = {line.strip() for line in output.splitlines() if line.strip()}
    if not all(_safe_changed_file(file_name) for file_name in files):
        return 1, files, "diff_changed_file_path_unsafe"
    if not files <= set(allowed_files):
        return 1, files, "diff_changed_files_outside_allowlist"
    return 0, files, None


def _git_diff_patch(
    cwd: Path, *revisions: str, allowed_files: frozenset[str]
) -> tuple[int, str, str | None]:
    command = ["git", "diff", "--binary", *revisions, "--", *sorted(allowed_files)]
    code, output = run_command(command, cwd=cwd)
    if code != 0:
        return code, "", "diff_patch_failed"
    return 0, output, None


def _apply_private_patch(
    *,
    cwd: Path,
    patch: str,
    reason_prefix: str,
) -> tuple[int, str | None]:
    if not patch.strip():
        return 0, None
    for command, reason in (
        (["git", "apply", "--check", "--binary"], f"{reason_prefix}_check_failed"),
        (["git", "apply", "--binary"], f"{reason_prefix}_apply_failed"),
    ):
        code, _output = run_command(command, cwd=cwd, input=patch)
        if code != 0:
            return code, reason
    return 0, None


def _verify_existing_wrong_base_recovery(
    *, path: Path, retained_path: Path, issue_number: int,
    source_repository: str, target_repository: str, branch: str,
    verified_base_sha: str, allowed_files: frozenset[str], base_ref: str,
) -> str | None:
    # Verification is read-only: never replay patches over an occupied path.
    if (retained_path.name != _source_issue_slug(issue_number, source_repository)
            or branch != issue_branch(issue_number, source_repository)):
        return "task_identity_mismatch"
    if path.is_symlink() or not path.is_dir():
        return "path_unsafe"
    for args, expected, reason in (
        (["rev-parse", "--show-toplevel"], str(path.resolve()), "repository_root_mismatch"),
        (["branch", "--show-current"], branch, "branch_mismatch"),
        (["rev-parse", "HEAD"], verified_base_sha, "base_mismatch"),
        (["rev-parse", f"refs/remotes/origin/{base_ref}"], verified_base_sha, "base_ref_mismatch"),
    ):
        code, output = run_command(["git", *args], cwd=path)
        if code or output.strip() != expected:
            return reason
    code, output = run_command(["git", "remote", "get-url", "origin"], cwd=path)
    if code or not _remote_url_matches_project_repo(output, target_repository):
        return "repository_mismatch"
    for ref in ("--absolute-git-dir", "--git-common-dir"):
        code, output = run_command(["git", "rev-parse", ref], cwd=path)
        if code or not output.strip():
            return "lock_state_unknown"
        git_dir = Path(output.strip())
        if not git_dir.is_absolute():
            git_dir = path / git_dir
        try:
            if (any(git_dir.rglob("*.lock")) or any(
                (git_dir / name).exists() for name in (
                    "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD",
                    "rebase-apply", "rebase-merge", "sequencer",
                )
            )):
                return "locked"
        except OSError:
            return "lock_state_unknown"
    if not allowed_files or not all(_safe_changed_file(f) for f in allowed_files):
        return "allowlist_unsafe"
    # Only UNTRACKED Runner/Codex bookkeeping may be exempt from the source
    # allowlist. Tracked/staged changes and ignored files remain fail-closed.
    tracked_files: set[str] = set()
    untracked_files: set[str] = set()
    ignored_files: set[str] = set()
    for args, destination in (
        (["diff", "--name-only", "HEAD", "--"], tracked_files),
        (["diff", "--cached", "--name-only", "--"], tracked_files),
        (["ls-files", "--others", "--exclude-standard"], untracked_files),
        (["ls-files", "--others", "--ignored", "--exclude-standard"], ignored_files),
    ):
        code, names, _ = _git_name_lines(["git", *args], path)
        if code:
            return "status_discovery_failed"
        destination.update(names)
    if not all(_safe_changed_file(f) for f in tracked_files):
        return "file_path_unsafe"
    if not tracked_files <= allowed_files:
        return "files_outside_allowlist"
    # Ignored files may conceal unknown content; do not grant an exception.
    if ignored_files:
        if not all(_safe_changed_file(f) for f in ignored_files):
            return "file_path_unsafe"
        return "files_outside_allowlist"
    source_untracked: set[str] = set()
    metadata_untracked: set[str] = set()
    for name in untracked_files:
        if _is_approved_runner_codex_metadata_untracked_path(name):
            # The approved metadata prefix alone is not path validation.
            # Reject traversal, control/quoted names and path aliases.
            if (name.startswith(("/", "~")) or "\\" in name or "://" in name
                    or re.fullmatch(r"[A-Za-z0-9._/-]+", name) is None
                    or any(part in {"", ".", ".."} for part in name.split("/"))):
                return "file_path_unsafe"
            metadata_untracked.add(name)
        elif _safe_changed_file(name):
            source_untracked.add(name)
        else:
            return "file_path_unsafe"
    if not source_untracked <= allowed_files:
        return "files_outside_allowlist"
    files = tracked_files | source_untracked | metadata_untracked
    for name in files:
        candidate = path / name
        if not _path_is_relative_to(candidate, path):
            return "file_path_escape"
        try:
            if candidate.is_symlink() or (candidate.exists() and not candidate.is_file()):
                return "file_not_regular"
        except OSError:
            return "file_stat_failed"
    return None


def _prepare_wrong_base_recovery_worktree(
    *,
    issue_number: int,
    coordinator_workdir: str | Path,
    retained_path: Path,
    target_repository: str,
    source_repository: str,
    base_ref: str,
    verified_base_sha: str,
    branch: str,
    origin_url: str,
    allowed_files: frozenset[str],
    outputs: list[str],
) -> tuple[int, str | None, Path]:
    recovery_path = _bounded_wrong_base_recovery_path(retained_path, verified_base_sha)
    try:
        ensure_safe_target_repository_worktree_path(target_repository, recovery_path)
    except ValueError:
        return 1, "wrong_base_recovery_path_unsafe", recovery_path
    if recovery_path.exists() or recovery_path.is_symlink():
        reason = _verify_existing_wrong_base_recovery(
            path=recovery_path, retained_path=retained_path,
            issue_number=issue_number, source_repository=source_repository,
            target_repository=target_repository, branch=branch,
            verified_base_sha=verified_base_sha, allowed_files=allowed_files,
            base_ref=base_ref,
        )
        if reason is not None:
            return 1, f"wrong_base_recovery_existing_{reason}", recovery_path
        outputs.append("wrong_base_recovery=reused verified_existing_target=true")
        return 0, None, recovery_path

    merge_base_command = ["git", "merge-base", "--all", "HEAD", verified_base_sha]
    code, output = run_command(merge_base_command, cwd=retained_path)
    outputs.append(format_command_output(merge_base_command, output))
    merge_bases = [line.strip().lower() for line in output.splitlines() if line.strip()]
    if code != 0 or len(merge_bases) != 1 or _HEAD_SHA_RE.fullmatch(merge_bases[0]) is None:
        return code or 1, "wrong_base_recovery_ambiguous_merge_base", recovery_path
    merge_base = merge_bases[0]

    code, committed_files, reason = _git_diff_name_set(
        retained_path, merge_base, "HEAD", allowed_files=allowed_files
    )
    if code != 0 or reason is not None:
        return code or 1, f"wrong_base_recovery_committed_{reason}", recovery_path
    code, dirty_files, reason = _git_diff_name_set(
        retained_path, "HEAD", allowed_files=allowed_files
    )
    if code != 0 or reason is not None:
        return code or 1, f"wrong_base_recovery_dirty_{reason}", recovery_path

    code, untracked_files, _output = _git_name_lines(
        ["git", "ls-files", "--others", "--exclude-standard"], retained_path
    )
    if code != 0:
        return code, "wrong_base_recovery_untracked_discovery_failed", recovery_path
    retained_untracked = {
        file_name
        for file_name in untracked_files
        if not _is_approved_runner_codex_metadata_untracked_path(file_name)
    }
    if not retained_untracked <= set(allowed_files):
        return 1, "wrong_base_recovery_untracked_files_outside_allowlist", recovery_path
    for file_name in sorted(retained_untracked):
        source = retained_path / file_name
        if not _path_is_relative_to(source, retained_path):
            return 1, "wrong_base_recovery_untracked_source_path_escape", recovery_path
        try:
            file_stat = source.lstat()
        except OSError:
            return 1, "wrong_base_recovery_untracked_stat_failed", recovery_path
        if stat.S_ISLNK(file_stat.st_mode) or not stat.S_ISREG(file_stat.st_mode):
            return 1, "wrong_base_recovery_untracked_not_regular", recovery_path

    if not dirty_files and not retained_untracked:
        return 1, "wrong_base_recovery_dirty_delta_missing", recovery_path

    all_transplanted_files = committed_files | dirty_files | retained_untracked
    if not all_transplanted_files <= set(allowed_files):
        return 1, "wrong_base_recovery_changed_files_outside_allowlist", recovery_path

    code, committed_patch, reason = _git_diff_patch(
        retained_path, merge_base, "HEAD", allowed_files=allowed_files
    )
    if code != 0 or reason is not None:
        return code or 1, f"wrong_base_recovery_committed_{reason}", recovery_path
    code, dirty_patch, reason = _git_diff_patch(
        retained_path, "HEAD", allowed_files=allowed_files
    )
    if code != 0 or reason is not None:
        return code or 1, f"wrong_base_recovery_dirty_{reason}", recovery_path

    clone_command = [
        "git",
        "clone",
        "--local",
        "--no-hardlinks",
        "--no-checkout",
        str(Path(coordinator_workdir).resolve()),
        str(recovery_path),
    ]
    code, output = run_command(clone_command, cwd=coordinator_workdir)
    outputs.append(format_command_output(clone_command, output))
    if code != 0:
        return code, "wrong_base_recovery_clone_failed", recovery_path

    setup_commands = (
        (["git", "remote", "set-url", "origin", origin_url], recovery_path),
        (
            [
                "git",
                "fetch",
                "origin",
                f"refs/heads/{base_ref}:refs/remotes/origin/{base_ref}",
            ],
            recovery_path,
        ),
        (["git", "rev-parse", f"refs/remotes/origin/{base_ref}"], recovery_path),
        (["git", "checkout", "-B", branch, verified_base_sha], recovery_path),
    )
    for command, cwd in setup_commands:
        code, output = run_command(command, cwd=cwd)
        if command[:3] == ["git", "remote", "set-url"]:
            outputs.append("$ git remote set-url origin <coordinator-origin>\n" + output)
        else:
            outputs.append(format_command_output(command, output))
        if code != 0:
            return code, "wrong_base_recovery_setup_failed", recovery_path
        if command[:3] == ["git", "rev-parse", f"refs/remotes/origin/{base_ref}"]:
            fetched_sha = output.strip().lower()
            if fetched_sha != verified_base_sha:
                return 1, "wrong_base_recovery_base_drift", recovery_path

    code, reason = _apply_private_patch(
        cwd=recovery_path,
        patch=committed_patch,
        reason_prefix="wrong_base_recovery_committed_patch",
    )
    if code != 0 or reason is not None:
        return code or 1, reason or "wrong_base_recovery_committed_patch_failed", recovery_path
    code, reason = _apply_private_patch(
        cwd=recovery_path,
        patch=dirty_patch,
        reason_prefix="wrong_base_recovery_dirty_patch",
    )
    if code != 0 or reason is not None:
        return code or 1, reason or "wrong_base_recovery_dirty_patch_failed", recovery_path

    for file_name in sorted(retained_untracked):
        source = retained_path / file_name
        destination = recovery_path / file_name
        if not _path_is_relative_to(source, retained_path):
            return 1, "wrong_base_recovery_untracked_source_path_escape", recovery_path
        if not _path_is_relative_to(destination, recovery_path):
            return 1, "wrong_base_recovery_untracked_destination_path_escape", recovery_path
        if destination.exists() or destination.is_symlink():
            return 1, "wrong_base_recovery_untracked_destination_conflict", recovery_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        shutil.copymode(source, destination, follow_symlinks=False)

    code, recovery_files, reason = _git_diff_name_set(
        recovery_path, "HEAD", allowed_files=allowed_files
    )
    if code != 0 or reason is not None:
        return code or 1, f"wrong_base_recovery_final_{reason}", recovery_path
    code, recovery_untracked, _output = _git_name_lines(
        ["git", "ls-files", "--others", "--exclude-standard"], recovery_path
    )
    if code != 0:
        return code, "wrong_base_recovery_final_untracked_discovery_failed", recovery_path
    recovery_untracked_set = {
        file_name
        for file_name in recovery_untracked
        if not _is_approved_runner_codex_metadata_untracked_path(file_name)
    }
    if (recovery_files | recovery_untracked_set) != all_transplanted_files:
        return 1, "wrong_base_recovery_final_changed_files_mismatch", recovery_path

    outputs.append(
        "wrong_base_recovery=prepared "
        f"source_issue={issue_number} "
        f"source_repository={source_repository} "
        f"retained_worktree={retained_path} "
        f"recovery_worktree={recovery_path} "
        f"transplanted_files_count={len(recovery_files)}"
    )
    return 0, None, recovery_path


def prepare_git_issue_worktree(
    issue_number: int,
    coordinator_workdir: str | Path,
    path: Path,
    *,
    target_repository: str | None = None,
    source_repository: str = QUEUE_REPOSITORY,
    base: str | None = None,
    base_sha: str | None = None,
    continuation_gate: CodegenDirtyContinuationGate | None = None,
) -> tuple[int, str, Path]:
    branch = issue_branch(issue_number, source_repository)
    outputs: list[str] = []
    base_ref = base or "main"
    validation_failure = _target_base_validation_failure(base, base_sha)
    if validation_failure is not None:
        return 1, _format_base_preparation_failure(validation_failure, base), path

    if path.exists():
        status_command = ["git", "status", "--short"]
        code, status_output = run_command(status_command, cwd=path)
        outputs.append(format_command_output(status_command, status_output))
        if code != 0:
            return (
                code,
                "Existing issue worktree needs cleanup before reuse.\n\n"
                + "\n".join(outputs),
                path,
            )
        if status_output.strip() and continuation_gate is None:
            return (
                1,
                "Existing issue worktree is dirty; cleanup is required before reuse.\n\n"
                + "\n".join(outputs),
                path,
            )
        branch_command = ["git", "branch", "--show-current"]
        code, branch_output = run_command(branch_command, cwd=path)
        outputs.append(format_command_output(branch_command, branch_output))
        if code != 0:
            return (
                code,
                "Existing issue worktree needs cleanup before reuse.\n\n"
                + "\n".join(outputs),
                path,
            )
        if branch_output.strip() != branch:
            return (
                1,
                "Existing issue worktree is on the wrong branch; cleanup is "
                f"required before reuse. Expected {branch!r}.\n\n"
                + "\n".join(outputs),
                path,
            )
        if target_repository is not None:
            remote_command = ["git", "remote", "get-url", "origin"]
            code, output = run_command(remote_command, cwd=path)
            outputs.append(format_command_output(remote_command, output))
            if code != 0 or not _remote_url_matches_project_repo(
                output, target_repository
            ):
                return (
                    code or 1,
                    _format_base_preparation_failure("source_repository_mismatch")
                    + "\n\n"
                    + "\n".join(outputs),
                    path,
                )
            retained_origin_url = output.strip()
        else:
            retained_origin_url = ""
        if status_output.strip():
            gate_failure = _retained_dirty_continuation_gate_failure(
                issue_number=issue_number,
                source_repository=source_repository,
                target_repository=target_repository,
                path=path,
                branch=branch,
                gate=continuation_gate,
            )
            if gate_failure is not None:
                return (
                    1,
                    "Existing issue worktree is dirty; cleanup is required before reuse.\n"
                    f"reason={gate_failure}\n\n"
                    + "\n".join(outputs),
                    path,
                )
            outputs.append(
                "retained_dirty_continuation_gate=allowed "
                f"allowed_files_count={len(continuation_gate.allowed_files) if continuation_gate else 0}"
            )
        if base is not None:
            code, verified_sha_or_reason = _fetch_and_verify_target_base(
                cwd=path,
                base=base_ref,
                base_sha=base_sha,
                outputs=outputs,
            )
            if code != 0:
                return (
                    code,
                    _format_base_preparation_failure(str(verified_sha_or_reason), base)
                    + "\n\n"
                    + "\n".join(outputs),
                    path,
                )
            ancestor_command = [
                "git",
                "merge-base",
                "--is-ancestor",
                str(verified_sha_or_reason),
                "HEAD",
            ]
            code, output = run_command(ancestor_command, cwd=path)
            outputs.append(format_command_output(ancestor_command, output))
            if code != 0:
                if (
                    target_repository is not None
                    and status_output.strip()
                    and continuation_gate is not None
                ):
                    (
                        recovery_code,
                        recovery_reason,
                        recovery_path,
                    ) = _prepare_wrong_base_recovery_worktree(
                        issue_number=issue_number,
                        coordinator_workdir=coordinator_workdir,
                        retained_path=path,
                        target_repository=target_repository,
                        source_repository=source_repository,
                        base_ref=base_ref,
                        verified_base_sha=str(verified_sha_or_reason),
                        branch=branch,
                        origin_url=retained_origin_url,
                        allowed_files=continuation_gate.allowed_files,
                        outputs=outputs,
                    )
                    if recovery_code == 0:
                        return 0, "\n".join(outputs), recovery_path
                    return (
                        recovery_code,
                        _format_base_preparation_failure(
                            recovery_reason or "wrong_base_recovery_failed", base
                        )
                        + "\n\n"
                        + "\n".join(outputs),
                        path,
                    )
                return (
                    1,
                    _format_base_preparation_failure(
                        "existing_worktree_wrong_base", base
                    )
                    + "\n\n"
                    + "\n".join(outputs),
                    path,
                )
        return 0, "\n".join(outputs), path

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return 1, f"Unable to create worktree root {path.parent}:\n{exc}", path

    remote_code, remote_output = run_command(
        ["git", "remote", "get-url", "origin"], cwd=coordinator_workdir
    )
    if remote_code != 0:
        return 1, "Unable to read coordinator origin URL.", path
    origin_url = remote_output.strip()
    if not origin_url:
        return 1, "Coordinator origin URL is empty.", path
    if target_repository is not None and not _remote_url_matches_project_repo(
        origin_url, target_repository
    ):
        return 1, _format_base_preparation_failure("source_repository_mismatch"), path

    if base is None:
        commands = (
            (["git", "fetch", "origin"], coordinator_workdir),
            (
                [
                    "git",
                    "clone",
                    "--local",
                    "--no-hardlinks",
                    "--no-checkout",
                    str(Path(coordinator_workdir).resolve()),
                    str(path),
                ],
                coordinator_workdir,
            ),
            (["git", "fetch", "origin"], path),
            (["git", "checkout", "-B", branch, "origin/main"], path),
        )
        for command, cwd in commands:
            code, output = run_command(command, cwd=cwd)
            outputs.append(format_command_output(command, output))
            if code != 0:
                return code, "\n".join(outputs), path
            if command[1] == "clone":
                config_code, config_output = run_command(
                    ["git", "remote", "set-url", "origin", origin_url], cwd=path
                )
                outputs.append(
                    "$ git remote set-url origin <coordinator-origin>\n" + config_output
                )
                if config_code != 0:
                    return config_code, "\n".join(outputs), path
        return 0, "\n".join(outputs), path

    code, verified_sha_or_reason = _fetch_and_verify_target_base(
        cwd=coordinator_workdir,
        base=base_ref,
        base_sha=base_sha,
        outputs=outputs,
    )
    if code != 0:
        return (
            code,
            _format_base_preparation_failure(str(verified_sha_or_reason), base)
            + "\n\n"
            + "\n".join(outputs),
            path,
        )

    commands = (
        (
            [
                "git",
                "clone",
                "--local",
                "--no-hardlinks",
                "--no-checkout",
                str(Path(coordinator_workdir).resolve()),
                str(path),
            ],
            coordinator_workdir,
        ),
        (
            [
                "git",
                "fetch",
                "origin",
                f"refs/heads/{base_ref}:refs/remotes/origin/{base_ref}",
            ],
            path,
        ),
        (["git", "rev-parse", f"refs/remotes/origin/{base_ref}"], path),
        (["git", "checkout", "-B", branch, f"origin/{base_ref}"], path),
    )
    for command, cwd in commands:
        code, output = run_command(command, cwd=cwd)
        outputs.append(format_command_output(command, output))
        if code != 0:
            return code, "\n".join(outputs), path
        if command[:3] == ["git", "rev-parse", f"refs/remotes/origin/{base_ref}"]:
            fetched_sha = output.strip().lower()
            if _HEAD_SHA_RE.fullmatch(fetched_sha) is None or (
                base_sha is not None and fetched_sha != base_sha
            ):
                return (
                    1,
                    _format_base_preparation_failure("base_sha_mismatch", base)
                    + "\n\n"
                    + "\n".join(outputs),
                    path,
                )
        if command[1] == "clone":
            config_code, config_output = run_command(
                ["git", "remote", "set-url", "origin", origin_url], cwd=path
            )
            outputs.append(
                "$ git remote set-url origin <coordinator-origin>\n" + config_output
            )
            if config_code != 0:
                return config_code, "\n".join(outputs), path
    return 0, "\n".join(outputs), path


def prepare_issue_branch(
    issue_number: int,
    coordinator_workdir: str | Path,
    *,
    continuation_gate: CodegenDirtyContinuationGate | None = None,
) -> tuple[int, str, Path]:
    if continuation_gate is None:
        return prepare_issue_worktree(issue_number, coordinator_workdir)
    return prepare_issue_worktree(
        issue_number,
        coordinator_workdir,
        continuation_gate=continuation_gate,
    )


def _format_existing_pr_worktree_failure(reason: str) -> str:
    return "\n".join(("Existing PR worktree preparation failed.", f"reason={reason}"))


def _existing_pr_worktree_pr_block_reason(
    request: CodegenExistingPrWorktreeRequest,
    pr_state: dict[str, Any],
    *,
    expected_head_branch: str | None,
    final: bool = False,
) -> str | None:
    prefix = "final_" if final else ""
    if pr_state.get("number") != request.pr_number:
        return f"{prefix}pr_number_mismatch"
    if str(pr_state.get("state") or "").upper() != "OPEN":
        return f"{prefix}pr_not_open"
    head_sha = str(pr_state.get("headRefOid") or "").lower()
    head_branch = str(pr_state.get("headRefName") or "")
    if head_sha != request.expected_head_sha:
        return f"{prefix}pr_head_sha_mismatch"
    if expected_head_branch is not None and head_branch != expected_head_branch:
        return f"{prefix}pr_head_branch_mismatch"
    if not _safe_target_base_branch_name(head_branch):
        return f"{prefix}pr_head_branch_unsafe"
    return None


def prepare_issue_worktree_from_existing_pr_head(
    issue_number: int,
    coordinator_workdir: str | Path,
    request: CodegenExistingPrWorktreeRequest,
    *,
    continuation_gate: CodegenDirtyContinuationGate | None = None,
) -> tuple[int, str, Path]:
    path = ensure_safe_worktree_path(issue_worktree_path(issue_number))
    branch = issue_branch(issue_number)
    outputs: list[str] = []
    try:
        pr_state, metadata_source = _get_pr_branch_validation_state(REPO, request.pr_number)
    except RuntimeError:
        return 1, _format_existing_pr_worktree_failure("pr_metadata_unavailable"), path
    head_branch = str(pr_state.get("headRefName") or "")
    expected_head_branch = request.expected_head_branch or head_branch
    pr_block_reason = _existing_pr_worktree_pr_block_reason(
        request, pr_state, expected_head_branch=expected_head_branch
    )
    if pr_block_reason is not None:
        return 1, _format_existing_pr_worktree_failure(pr_block_reason), path

    if path.exists():
        checks = (
            (["git", "status", "--short"], "dirty"),
            (["git", "branch", "--show-current"], "branch"),
        )
        dirty_worktree = False
        for command, check_name in checks:
            code, output = run_command(command, cwd=path)
            outputs.append(format_command_output(command, output))
            if code != 0:
                return code, "\n".join(outputs), path
            if check_name == "dirty" and output.strip():
                dirty_worktree = True
            if check_name == "branch" and output.strip() != branch:
                return (
                    1,
                    _format_existing_pr_worktree_failure("existing_worktree_wrong_branch")
                    + "\n\n"
                    + "\n".join(outputs),
                    path,
                )
        remote_command = ["git", "remote", "get-url", "origin"]
        code, output = run_command(remote_command, cwd=path)
        outputs.append(format_command_output(remote_command, output))
        if code != 0 or not _remote_url_matches_project_repo(output, REPO):
            return (
                code or 1,
                _format_existing_pr_worktree_failure("source_repository_mismatch")
                + "\n\n"
                + "\n".join(outputs),
                path,
            )
        if dirty_worktree:
            gate_failure = _retained_dirty_continuation_gate_failure(
                issue_number=issue_number,
                source_repository=QUEUE_REPOSITORY,
                target_repository=None,
                path=path,
                branch=branch,
                gate=continuation_gate,
            )
            if gate_failure is not None:
                return (
                    1,
                    _format_existing_pr_worktree_failure("existing_worktree_dirty")
                    + f"\nreason={gate_failure}\n\n"
                    + "\n".join(outputs),
                    path,
                )
            rev_command = ["git", "rev-parse", "HEAD"]
            code, output = run_command(rev_command, cwd=path)
            outputs.append(format_command_output(rev_command, output))
            local_head_sha = output.strip().lower()
            if (
                code != 0
                or _HEAD_SHA_RE.fullmatch(local_head_sha) is None
                or local_head_sha != request.expected_head_sha
            ):
                return (
                    code or 1,
                    _format_existing_pr_worktree_failure("local_head_sha_mismatch")
                    + "\n\n"
                    + "\n".join(outputs),
                    path,
                )
            outputs.append(
                "retained_dirty_continuation_gate=allowed "
                f"allowed_files_count={len(continuation_gate.allowed_files) if continuation_gate else 0}"
            )
            try:
                final_pr_state, final_metadata_source = _get_pr_branch_validation_state(
                    REPO, request.pr_number
                )
            except RuntimeError:
                return (
                    1,
                    _format_existing_pr_worktree_failure("final_pr_metadata_unavailable")
                    + "\n\n"
                    + "\n".join(outputs),
                    path,
                )
            final_reason = _existing_pr_worktree_pr_block_reason(
                request,
                final_pr_state,
                expected_head_branch=expected_head_branch,
                final=True,
            )
            if final_reason is not None:
                return (
                    1,
                    _format_existing_pr_worktree_failure(final_reason)
                    + "\n\n"
                    + "\n".join(outputs),
                    path,
                )
            return 0, "\n".join(
                [
                    f"pr_metadata_source={metadata_source}",
                    f"final_pr_metadata_source={final_metadata_source}",
                    *outputs,
                ]
            ), path
        fetch_command = [
            "git",
            "fetch",
            "origin",
            f"refs/heads/{head_branch}:refs/remotes/origin/{head_branch}",
        ]
        code, output = run_command(fetch_command, cwd=path)
        outputs.append(format_command_output(fetch_command, output))
        if code != 0:
            return code, "\n".join(outputs), path
        rev_command = ["git", "rev-parse", f"refs/remotes/origin/{head_branch}"]
        code, output = run_command(rev_command, cwd=path)
        outputs.append(format_command_output(rev_command, output))
        fetched_sha = output.strip().lower()
        if code != 0 or fetched_sha != request.expected_head_sha:
            return (
                code or 1,
                _format_existing_pr_worktree_failure("fetched_pr_head_sha_mismatch")
                + "\n\n"
                + "\n".join(outputs),
                path,
            )
        checkout_command = ["git", "checkout", "-B", branch, request.expected_head_sha]
        code, output = run_command(checkout_command, cwd=path)
        outputs.append(format_command_output(checkout_command, output))
        if code != 0:
            return code, "\n".join(outputs), path
        return 0, "\n".join([f"pr_metadata_source={metadata_source}", *outputs]), path

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return 1, f"Unable to create worktree root {path.parent}:\n{exc}", path

    remote_code, remote_output = run_command(
        ["git", "remote", "get-url", "origin"], cwd=coordinator_workdir
    )
    if remote_code != 0:
        return 1, "Unable to read coordinator origin URL.", path
    origin_url = remote_output.strip()
    if not origin_url:
        return 1, "Coordinator origin URL is empty.", path

    commands = (
        (
            [
                "git",
                "clone",
                "--local",
                "--no-hardlinks",
                "--no-checkout",
                str(Path(coordinator_workdir).resolve()),
                str(path),
            ],
            coordinator_workdir,
        ),
        (
            [
                "git",
                "fetch",
                "origin",
                f"refs/heads/{head_branch}:refs/remotes/origin/{head_branch}",
            ],
            path,
        ),
        (["git", "rev-parse", f"refs/remotes/origin/{head_branch}"], path),
        (["git", "checkout", "-B", branch, request.expected_head_sha], path),
    )
    for command, cwd in commands:
        code, output = run_command(command, cwd=cwd)
        outputs.append(format_command_output(command, output))
        if code != 0:
            return code, "\n".join(outputs), path
        if command[1] == "clone":
            config_code, config_output = run_command(
                ["git", "remote", "set-url", "origin", origin_url], cwd=path
            )
            outputs.append(
                "$ git remote set-url origin <coordinator-origin>\n" + config_output
            )
            if config_code != 0:
                return config_code, "\n".join(outputs), path
        if command[:3] == ["git", "rev-parse", f"refs/remotes/origin/{head_branch}"]:
            fetched_sha = output.strip().lower()
            if fetched_sha != request.expected_head_sha:
                return (
                    1,
                    _format_existing_pr_worktree_failure(
                        "fetched_pr_head_sha_mismatch"
                    )
                    + "\n\n"
                    + "\n".join(outputs),
                    path,
                )
    return 0, "\n".join([f"pr_metadata_source={metadata_source}", *outputs]), path


def cleanup_git_issue_worktree(path: Path, coordinator_workdir: str | Path) -> tuple[int, str]:
    if not path.exists():
        return 0, ""
    cleanup_runtime_artifacts(path)
    try:
        shutil.rmtree(path)
    except OSError as exc:
        return 1, f"Unable to remove issue workspace {path}:\n{exc}"
    return 0, f"$ rm -rf {path}\nremoved"


def cleanup_issue_worktree(
    issue_number: int, coordinator_workdir: str | Path
) -> tuple[int, str]:
    try:
        path = ensure_safe_worktree_path(issue_worktree_path(issue_number))
    except ValueError as exc:
        return 1, str(exc)
    return cleanup_git_issue_worktree(path, coordinator_workdir)


def cleanup_target_repository_issue_worktree(
    target_repository: str,
    issue_number: int,
    source_repository: str = QUEUE_REPOSITORY,
) -> tuple[int, str]:
    try:
        path = ensure_safe_target_repository_worktree_path(
            target_repository,
            target_repository_issue_worktree_path(
                target_repository,
                issue_number,
                source_repository,
            ),
        )
    except ValueError as exc:
        return 1, str(exc)
    return cleanup_git_issue_worktree(path, target_repository_checkout_path(target_repository))


def cleanup_target_repository_issue_worktree_path(
    target_repository: str,
    path: str | Path,
) -> tuple[int, str]:
    try:
        safe_path = ensure_safe_target_repository_worktree_path(target_repository, path)
        checkout_path = target_repository_checkout_path(target_repository)
    except ValueError as exc:
        return 1, str(exc)
    return cleanup_git_issue_worktree(safe_path, checkout_path)


def issue_workspace_review_note(path: str | Path) -> str:
    return f"\n\nIssue workspace kept for review:\n`{path}`"


def report_runner_lane(report: str, task: RunnerTask | None) -> str:
    if (
        task is None
        or not task.has_lane_metadata
        and not task.has_target_project_metadata
        and not task.has_target_repository_metadata
    ):
        return report
    heading, *details = report.splitlines()
    metadata: list[str] = []
    if task.has_lane_metadata:
        metadata.append(f"Runner Lane: {task.lane.name}")
    if task.has_target_project_metadata:
        metadata.append(f"Target Project: {task.target_project}")
    if task.has_target_repository_metadata:
        metadata.append(f"Target Repository: {task.target_repository}")
    return "\n".join((heading, *metadata, *details))


def final_codex_answer(output: str, *, preserve_status_lines: bool = False) -> str:
    """Return the final Codex answer without echoed prompt/transcript text."""
    text = _ANSI_ESCAPE_RE.sub("", output or "")

    transcript_tail = _CODEX_TRANSCRIPT_TAIL_RE.search(text)
    workdir_boundary = text.find("\n--------\nworkdir:")
    prefix_cuts: list[int] = []
    if transcript_tail is not None:
        prefix_cuts.append(transcript_tail.start())
    if workdir_boundary != -1:
        prefix_cuts.append(workdir_boundary)
    if prefix_cuts:
        prefix = text[: min(prefix_cuts)].strip()
        if prefix:
            return prefix

    if preserve_status_lines:
        # Keep every explicit result in the final assistant turn so a later
        # result cannot hide an earlier conflicting or malformed declaration.
        in_fence = False
        assistant_offset: int | None = None
        offset = 0
        for line in text.splitlines(keepends=True):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
            elif not in_fence and line.strip() == "assistant":
                assistant_offset = offset + len(line)
            offset += len(line)
        if assistant_offset is not None and _CODEX_TRANSCRIPT_TAIL_RE.match(text):
            text = text[assistant_offset:]

    lines = text.splitlines(keepends=True)
    in_fence = False
    final_status_index: int | None = None
    offset = 0
    for line in lines:
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        elif not in_fence and (
            _FINAL_STATUS_DELIVERY_LINE_RE.match(line)
            or _FINAL_RESULT_LINE_RE.match(line)
        ):
            final_status_index = offset
        offset += len(line)
    if final_status_index is not None and not preserve_status_lines:
        text = text[final_status_index:]

    transcript_tail = _CODEX_TRANSCRIPT_TAIL_RE.search(text)
    cut = transcript_tail.start() if transcript_tail else len(text)
    workdir_boundary = text.find("\n--------\nworkdir:")
    if workdir_boundary != -1:
        cut = min(cut, workdir_boundary)
    return text[:cut].strip()


def _without_fenced_blocks(text: str) -> str:
    kept: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            kept.append(line)
    return "\n".join(kept)


def _first_final_status(output: str) -> str | None:
    result_status = _final_result_status(output)
    if result_status is not None:
        return result_status

    text = _ANSI_ESCAPE_RE.sub("", output or "").lstrip()
    first_line = text.splitlines()[0] if text else ""
    match = _FINAL_STATUS_LINE_RE.match(first_line)
    if match is not None:
        return match.group(1).upper()

    final_answer = _without_fenced_blocks(final_codex_answer(output))
    for line in final_answer.splitlines():
        match = _FINAL_STATUS_DELIVERY_LINE_RE.match(line)
        if match is not None:
            return match.group(1).upper()
    return None


def _final_result_status(output: str) -> str | None:
    final_answer = _without_fenced_blocks(
        final_codex_answer(output, preserve_status_lines=True)
    )
    result_lines = [
        line for line in final_answer.splitlines()
        if re.match(
            r"^\s*(?:[*_>`#-]+\s*|[0-9]+[.)]\s*)?RESULT\b", line, re.IGNORECASE
        )
    ]
    if not result_lines:
        return None
    if len(result_lines) != 1:
        return "BLOCKED"
    match = re.fullmatch(r"RESULT: (DONE|BLOCKED|NEEDS_OPERATOR)", result_lines[0])
    if match is None:
        return "BLOCKED"
    status = match.group(1)
    if status == "DONE":
        # Actual status declarations remain authoritative; ordinary prose
        # (including compliance notes such as "No firmware build") does not.
        for line in final_answer.splitlines():
            blocker = re.match(
                r"^\s*(BLOCKED|NEEDS_OPERATOR)(?:\s*:|\s*$)", line, re.IGNORECASE
            )
            if blocker is not None:
                return blocker.group(1).upper()
    return status


def blocked_output_marker(output: str) -> str | None:
    final_answer = _without_fenced_blocks(final_codex_answer(output))
    for marker, marker_re in zip(_BLOCKED_OUTPUT_MARKERS, _BLOCKED_OUTPUT_MARKER_RES):
        if marker_re.search(final_answer):
            return marker
    return None


def classify_codex_task_result(output: str, exit_code: int) -> CodexTaskResult:
    if exit_code != 0:
        return CodexTaskResult("BLOCKED", f"exit code {exit_code}")

    status = _first_final_status(output)
    if status is not None:
        if status == "DONE":
            return CodexTaskResult("DONE")
        return CodexTaskResult("BLOCKED", blocked_output_marker(output) or status)

    marker = blocked_output_marker(output)
    if marker is not None:
        return CodexTaskResult("BLOCKED", marker)
    return CodexTaskResult("DONE")


def control_recovery_db_path() -> Path:
    if ROOT != MODULE_ROOT:
        return ROOT / ".codex" / "control_recovery.sqlite3"
    return production_control_recovery_db_path()


def public_safe_failure_packet(
    *,
    failure_class: FailureClass,
    failure_key: str,
    reason_class: str,
    task_kind: str = "runner_task",
    phase: str = "dispatch",
    capability: str | None = None,
    operation: str | None = None,
) -> dict[str, object]:
    packet: dict[str, object] = {
        "schema": CONTROL_RECOVERY_SCHEMA,
        "failure_class": failure_class.value,
        "failure_key": failure_key,
        "reason_class": reason_class,
        "task_kind": task_kind,
        "phase": phase,
        "route_type": "runner",
        "repository": REPO.replace("/", ":"),
        "max_attempts": 2,
        "backoff_seconds": 30,
    }
    if capability is not None:
        packet["capability"] = capability
    if operation is not None:
        packet["operation"] = operation
    packet["fingerprint"] = derive_failure_fingerprint(packet, failure_class=failure_class)
    return packet


def scheduler_db_path() -> Path:
    if ROOT != MODULE_ROOT:
        return ROOT / ".codex" / "scheduler.sqlite3"
    return production_scheduler_db_path()


def _codegen_recovery_schedule_id(issue_number: int) -> str:
    return f"control.codegen.issue-{issue_number}"


def _codegen_recovery_consumer_schedule_id(issue_number: int) -> str:
    return f"control.codegen.issue-{issue_number}.consumer"


def _codegen_recovery_failure_key(issue_number: int) -> str:
    return f"control:codegen-runtime:issue-{issue_number}"


def _codegen_recovery_packet(issue_number: int, output: str = "") -> dict[str, object]:
    return {
        "schema": CONTROL_RECOVERY_SCHEMA,
        "failure_class": FailureClass.CODEGEN_RUNTIME_UNHEALTHY.value,
        "failure_key": _codegen_recovery_failure_key(issue_number),
        "status": CODEGEN_UNKNOWN_VARIANT_MAX_MESSAGE,
        "output": output,
        "max_attempts": 3,
        "backoff_seconds": 60,
    }


def _recovery_schedule_spec(issue_number: int, now: int, output: str = "") -> ScheduleSpec:
    return ScheduleSpec.from_mapping(
        {
            "schema": "skeleton.schedule.v1",
            "schedule_id": _codegen_recovery_schedule_id(issue_number),
            "trigger_kind": "once",
            "cron_expression": None,
            "once_at": now,
            "timezone": "UTC",
            "route_type": "workflow",
            "route_id": "control_recovery",
            "approval_policy": "auto_run_low_risk",
            "overlap_policy": "queue_one",
            "misfire_policy": "run_once",
            "payload": {
                "privacy_boundary": PRIVACY_PUBLIC_SAFE,
                "bounded": True,
                "approved_capabilities": ["control:recovery"],
                "requested_capabilities": ["control:recovery"],
                "recovery_packet": _codegen_recovery_packet(issue_number, output),
            },
        }
    )


def _consumer_schedule_spec(issue_number: int, now: int, recovery_occurrence_id: str) -> ScheduleSpec:
    return ScheduleSpec.from_mapping(
        {
            "schema": "skeleton.schedule.v1",
            "schedule_id": _codegen_recovery_consumer_schedule_id(issue_number),
            "trigger_kind": "once",
            "cron_expression": None,
            "once_at": now,
            "timezone": "UTC",
            "route_type": "notify",
            "route_id": "same_issue_requeue",
            "approval_policy": "auto_run_low_risk",
            "overlap_policy": "queue_one",
            "misfire_policy": "run_once",
            "payload": {
                "privacy_boundary": PRIVACY_PUBLIC_SAFE,
                "bounded": True,
                "wait_for": recovery_occurrence_id,
                "issue_number": issue_number,
            },
        }
    )


def record_codegen_runtime_recovery_dependency(
    issue_number: int, codex_output: str, *, now: int | None = None
) -> str:
    current = int(time.time()) if now is None else now
    store = SchedulerStore(scheduler_db_path())
    store.initialize()
    recovery_schedule, _ = store.register(
        _recovery_schedule_spec(issue_number, current, codex_output),
        now=current,
    )
    recovery_id = stable_occurrence_id(
        recovery_schedule.spec.schedule_id, recovery_schedule.version, current
    )
    recovery_proposal = build_execution_proposal(
        recovery_schedule, occurrence_id=recovery_id, scheduled_for=current
    )
    store.create_occurrence(
        occurrence_id=recovery_id,
        schedule=recovery_schedule,
        scheduled_for=current,
        state="pending",
        reason="CODEGEN_RUNTIME_UNHEALTHY",
        proposal=recovery_proposal,
        now=current,
    )
    consumer_schedule, _ = store.register(
        _consumer_schedule_spec(issue_number, current, recovery_id),
        now=current,
    )
    consumer_id = stable_occurrence_id(
        consumer_schedule.spec.schedule_id, consumer_schedule.version, current
    )
    consumer_proposal = build_execution_proposal(
        consumer_schedule, occurrence_id=consumer_id, scheduled_for=current
    )
    consumer_proposal["payload"]["wait_for"] = recovery_id
    store.create_occurrence(
        occurrence_id=consumer_id,
        schedule=consumer_schedule,
        scheduled_for=current,
        state="waiting_dependency",
        reason="WAITING_RECOVERY",
        proposal=consumer_proposal,
        now=current,
    )
    return recovery_id


def _reactivate_same_issue(issue_number: int) -> None:
    code, output = run_command(
        [
            "gh",
            "issue",
            "edit",
            str(issue_number),
            "--repo",
            REPO,
            "--remove-label",
            LABEL_WAITING_DEPENDENCY,
            "--add-label",
            LABEL_READY,
        ]
    )
    if code != 0:
        raise RuntimeError(f"gh issue edit failed:\n{output}")


def run_due_codegen_recovery_for_issue(issue_number: int, *, now: int | None = None) -> dict[str, object]:
    current = int(time.time()) if now is None else now
    store = SchedulerStore(scheduler_db_path())
    store.initialize()

    def run_action(action_id: str) -> str:
        if action_id == "queue_reactivate":
            _reactivate_same_issue(issue_number)
            return _maintenance_report(
                "DONE",
                action_id,
                [f"reactivated_issue={issue_number}", "queue_label=runner:ready"],
                "met",
            )
        return RegisteredMaintenanceExecutor(
            dispatch_runtime_maintenance_task, str(ROOT)
        ).run(action_id, "")

    def run_canary(canary_id: str) -> bool:
        return maintenance_report_is_done(run_action(canary_id))

    dispatcher = SharedDispatcher.for_control_recovery(
        recovery_db_path=str(control_recovery_db_path()),
        action_executor=run_action,
        canary_executor=run_canary,
        now=current,
    )
    return SchedulerEngine(store).tick(now=current, dispatcher=dispatcher)


def reconcile_scheduler_on_poll(*, now: int | None = None) -> dict[str, object]:
    current = int(time.time()) if now is None else now
    store = SchedulerStore(scheduler_db_path())
    store.initialize()
    return SchedulerEngine(store).tick(now=current, dispatcher=None)


def runner_report_status(report: str) -> str:
    status = _first_final_status(report)
    if status != "DONE":
        return "BLOCKED"
    report_without_fences = _without_fenced_blocks(report)
    if blocked_output_marker(report_without_fences) is not None:
        return "BLOCKED"
    if _REPORT_OPERATOR_REQUIRED_RE.search(report_without_fences) is not None:
        return "BLOCKED"
    if report.startswith(_LOCAL_WORKTREE_DONE_PREFIX) and not _has_local_worktree_success_evidence(
        report
    ):
        return "BLOCKED"
    if (
        "Codex completed successfully and produced file changes." in report
        and not extract_pr_url(report)
    ):
        return "BLOCKED"
    return "DONE"


def _has_local_worktree_success_evidence(report: str) -> bool:
    required_fragments = (
        _LOCAL_WORKTREE_DONE_PREFIX,
        _LOCAL_WORKTREE_BOUNDED_FINALIZATION_EVIDENCE,
        "Selected Project: ",
        "Selected Repository: ",
        "Issue worktree: `",
        "Target-repo output: not created.",
        "Local worktree changed files:",
        "Local worktree git diff:",
        "Codex output:\n```",
    )
    return all(fragment in report for fragment in required_fragments)


def blocked_final_report(report: str) -> str:
    report = sanitize_public_report(report)
    marker = blocked_output_marker(report)
    if marker is not None:
        reason = f"blocked marker `{marker}` was present"
    elif (
        "Codex completed successfully and produced file changes." in report
        and not extract_pr_url(report)
    ):
        reason = "draft PR URL was missing from a file-change report"
    else:
        reason = "runner report did not meet completion criteria"
    return (
        "BLOCKED: Runner did not mark this task complete.\n\n"
        f"Reason: {reason}.\n\n"
        f"Runner report:\n```\n{report.strip()}\n```"
    )


def _blocked_codex_summary(output: str) -> str:
    # Keep the CLI transcript out of issue comments and leave room for retry
    # metadata. The next poll uses that metadata to enforce the one-time retry.
    answer = final_codex_answer(output, preserve_status_lines=True)
    if not answer:
        return "(no final answer)"
    return truncate_comment(answer, limit=BLOCKED_CODEX_OUTPUT_LIMIT)


def blocked_codex_output_report(
    codex_output: str,
    marker: str,
    issue_workdir: str,
) -> str:
    return (
        "BLOCKED: Codex output reported a blocked deliverable.\n\n"
        f"Blocked marker: {marker}\n\n"
        f"Codex output:\n```\n{_blocked_codex_summary(codex_output)}\n```"
        + issue_workspace_review_note(issue_workdir)
    )


def _is_graphql_rate_limit_error(output: str) -> bool:
    normalized = (output or "").lower()
    return "graphql" in normalized and "rate limit" in normalized


def _issue_comments_via_rest(
    issue_number: int, repository: str
) -> list[dict[str, Any]] | None:
    code, output = run_command(
        [
            "gh",
            "api",
            "--method",
            "GET",
            f"repos/{repository}/issues/{issue_number}/comments",
            "-f",
            "per_page=100",
        ]
    )
    if code != 0:
        return None
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, list):
        return None
    normalized: list[dict[str, Any]] = []
    for comment in parsed:
        if not isinstance(comment, dict):
            return None
        item = dict(comment)
        user = item.get("user")
        if "author" not in item and isinstance(user, Mapping):
            item["author"] = dict(user)
        normalized.append(item)
    return normalized


def _issue_labels_via_rest(issue_number: int, repository: str) -> frozenset[str]:
    code, output = run_command(
        [
            "gh",
            "api",
            "--method",
            "GET",
            f"repos/{repository}/issues/{issue_number}",
        ]
    )
    if code != 0:
        raise RuntimeError(f"gh REST issue label view failed:\n{output}")
    try:
        parsed = json.loads(output or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError("gh REST issue label view returned malformed JSON") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError("gh REST issue label view returned non-object JSON")
    return _issue_label_names(parsed)


def _set_issue_label_via_rest(
    issue_number: int,
    remove_labels: set[str],
    add: str,
    repository: str,
) -> None:
    labels = set(_issue_labels_via_rest(issue_number, repository))
    labels.difference_update(remove_labels)
    labels.add(add)
    command = [
        "gh",
        "api",
        "--method",
        "PATCH",
        f"repos/{repository}/issues/{issue_number}",
    ]
    for label in sorted(labels):
        command.extend(["-f", f"labels[]={label}"])
    code, output = run_command(command)
    if code != 0:
        raise RuntimeError(f"gh REST issue label edit failed:\n{output}")


def _post_issue_comment_via_rest(issue_number: int, body: str, repository: str) -> None:
    code, output = run_command(
        [
            "gh",
            "api",
            "--method",
            "POST",
            f"repos/{repository}/issues/{issue_number}/comments",
            "-f",
            f"body={truncate_comment(body)}",
        ]
    )
    if code != 0:
        raise RuntimeError(f"gh REST issue comment failed:\n{output}")


def _open_issues_for_label_via_rest(
    label: str, repository: str
) -> list[dict[str, Any]]:
    code, output = run_command(
        [
            "gh",
            "api",
            "--method",
            "GET",
            f"repos/{repository}/issues",
            "-f",
            "state=open",
            "-f",
            f"labels={label}",
            "-f",
            "per_page=100",
        ]
    )
    if code != 0:
        raise RuntimeError(f"gh REST issue list failed for {repository}:\n{output}")
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"gh REST issue list returned malformed JSON for {repository}"
        ) from exc
    if not isinstance(parsed, list):
        raise RuntimeError(
            f"gh REST issue list returned non-list JSON for {repository}"
        )
    issues: list[dict[str, Any]] = []
    for item in parsed:
        if not isinstance(item, dict):
            raise RuntimeError(
                f"gh REST issue list returned malformed item for {repository}"
            )
        if item.get("pull_request") is not None:
            continue
        labels = item.get("labels")
        if not isinstance(labels, list):
            raise RuntimeError(
                f"gh REST issue list returned malformed labels for {repository}"
            )
        normalized = dict(item)
        normalized["url"] = item.get("html_url") or item.get("url")
        normalized["closed"] = str(item.get("state") or "").lower() == "closed"
        if label not in _issue_label_names(normalized):
            continue
        if is_open_task_issue(normalized):
            issues.append(normalized)
    return issues


def _ready_issues_via_rest(repository: str) -> list[dict[str, Any]]:
    return _open_issues_for_label_via_rest(LABEL_READY, repository)


def get_ready_issues() -> list[dict[str, Any]]:
    code, output = run_command(
        [
            "gh",
            "issue",
            "list",
            "--repo",
            REPO,
            "--label",
            LABEL_READY,
            "--state",
            "open",
            "--search",
            "is:issue",
            "--json",
            "number,title,body,state,url,closed",
        ]
    )
    if code != 0:
        if _is_graphql_rate_limit_error(output):
            return sort_ready_issues_by_priority(_ready_issues_via_rest(REPO))
        raise RuntimeError(f"gh issue list failed:\n{output}")
    parsed = json.loads(output or "[]")
    if not isinstance(parsed, list):
        raise RuntimeError("gh issue list returned non-list JSON")
    return sort_ready_issues_by_priority(
        [issue for issue in parsed if is_open_task_issue(issue)]
    )


def _ready_issues_for_registered_source(
    source: RunnerVNextQueueSource,
) -> list[dict[str, Any]]:
    if source.repository == QUEUE_REPOSITORY:
        return get_ready_issues()
    code, output = run_command(
        [
            "gh",
            "issue",
            "list",
            "--repo",
            source.repository,
            "--label",
            LABEL_READY,
            "--state",
            "open",
            "--search",
            "is:issue",
            "--json",
            "number,title,body,state,url,closed,labels",
        ]
    )
    if code != 0:
        if _is_graphql_rate_limit_error(output):
            return _ready_issues_via_rest(source.repository)
        raise RuntimeError(f"gh issue list failed for {source.repository}:\n{output}")
    parsed = json.loads(output or "[]")
    if not isinstance(parsed, list):
        raise RuntimeError(
            f"gh issue list returned non-list JSON for {source.repository}"
        )
    return [issue for issue in parsed if isinstance(issue, dict) and is_open_task_issue(issue)]

def get_ready_issue_items() -> list[RunnerVNextQueueItem]:
    items: list[RunnerVNextQueueItem] = []
    seen: set[tuple[str, int]] = set()
    project_tree = load_runner_project_tree()
    for source in registered_runner_queue_sources(project_tree):
        for issue in _ready_issues_for_registered_source(source):
            number = issue.get("number")
            if not isinstance(number, int) or isinstance(number, bool):
                continue
            identity = (source.repository, number)
            if identity in seen:
                continue
            seen.add(identity)
            items.append(RunnerVNextQueueItem(source=source, issue=issue))
    return sorted(items, key=runner_vnext_queue_item_priority_key)


def sort_ready_issues_by_priority(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(issues, key=_ready_issue_priority_key)


def _ready_issue_priority_key(issue: dict[str, Any]) -> tuple[int, int]:
    labels = _issue_label_names(issue)
    if LABEL_RUN_NOW in labels:
        priority = 0
    elif LABEL_PRIORITY_1 in labels:
        priority = 1
    else:
        priority = 2
    number = issue.get("number")
    deterministic_number = int(number) if isinstance(number, int) and not isinstance(number, bool) else 0
    return priority, deterministic_number


def _issue_label_names(issue: Mapping[str, Any]) -> frozenset[str]:
    labels = issue.get("labels", [])
    if not isinstance(labels, list):
        return frozenset()
    names: set[str] = set()
    for label in labels:
        if isinstance(label, Mapping) and isinstance(label.get("name"), str):
            names.add(str(label["name"]))
        elif isinstance(label, str):
            names.add(label)
    return frozenset(names)


def is_pull_request_item(item: dict[str, Any]) -> bool:
    if item.get("pull_request") is not None:
        return True
    url = str(item.get("url") or item.get("html_url") or "")
    return "/pull/" in url or "/pulls/" in url


def is_open_task_issue(item: dict[str, Any]) -> bool:
    if is_pull_request_item(item):
        return False
    if item.get("closed") is True:
        return False
    state = item.get("state")
    return state is None or str(state).lower() == "open"


def label_names(labels: Any) -> set[str]:
    names: set[str] = set()
    if not isinstance(labels, list):
        return names
    for label in labels:
        if isinstance(label, str):
            names.add(label)
        elif isinstance(label, dict) and isinstance(label.get("name"), str):
            names.add(label["name"])
    return names


def task_fence_block_reason(body: str) -> str | None:
    lines = (body or "").splitlines()
    index = 0
    while index < len(lines):
        if _TASK_FENCE_OPEN_LINE_RE.match(lines[index]) is None:
            index += 1
            continue
        closing_index: int | None = None
        for candidate_index, candidate in enumerate(lines[index + 1 :], start=index + 1):
            if _FENCE_CLOSE_LINE_RE.match(candidate):
                closing_index = candidate_index
                break
        if closing_index is not None:
            index = closing_index + 1
            continue
        return (
            "missing_closing_task_fence: task fence starts with ```task but "
            "does not include a closing ``` fence."
        )
    return None


def extract_task_block(body: str) -> str | None:
    lines = (body or "").splitlines()
    for index, line in enumerate(lines):
        if _TASK_FENCE_OPEN_LINE_RE.match(line) is None:
            continue
        task_lines: list[str] = []
        for candidate in lines[index + 1 :]:
            if _FENCE_CLOSE_LINE_RE.match(candidate):
                return "\n".join(task_lines).strip()
            task_lines.append(candidate)
        return None
    return None


def extract_runner_lane(body: str) -> tuple[RunnerLane | None, str | None]:
    metadata = (body or "").split("```task", 1)[0]
    lane_name = _body_field(metadata, "Runner Lane") or _body_field(metadata, "Lane")
    if lane_name is None:
        return DEFAULT_RUNNER_LANE, None
    if lane_name not in ALLOWED_RUNNER_LANES:
        allowed = ", ".join(f"`{name}`" for name in sorted(ALLOWED_RUNNER_LANES))
        return None, f"Runner lane `{lane_name}` is not allowlisted. Use {allowed}."
    return RunnerLane(lane_name), None


def _project_id_for_repo(project_tree: dict[str, Any], repo: str) -> str:
    for project_id, project in project_tree["projects"].items():
        if project["repo"] == repo:
            return project_id
    raise KeyError(f"unknown repo {repo!r}.")


def _target_repository_metadata_field(metadata: str) -> tuple[str | None, str | None]:
    for field in TARGET_REPOSITORY_METADATA_FIELDS:
        value = _body_field(metadata, field)
        if value is not None:
            return value, field
    return None, None


def resolve_target_project_metadata(
    body: str,
    default_repository: str = QUEUE_REPOSITORY,
) -> tuple[str | None, str | None, str | None]:
    metadata = (body or "").split("```task", 1)[0]
    task_fields = _shadow_task_block_mapping(body)
    target_project = _body_field(metadata, "Target Project")
    metadata_target_repository, _target_repository_field = (
        _target_repository_metadata_field(metadata)
    )
    task_target_repository = _normalize_optional_text(task_fields.get("repo"))
    if (
        metadata_target_repository is not None
        and task_target_repository is not None
        and metadata_target_repository != task_target_repository
    ):
        return (
            None,
            None,
            "Target Repository metadata and task repo resolve to different repositories.",
        )
    target_repository = metadata_target_repository or task_target_repository
    project_tree = load_runner_project_tree()

    if target_project is None and target_repository is None:
        try:
            default_project = get_project_by_repo(project_tree, default_repository)
            default_project_id = _project_id_for_repo(project_tree, default_repository)
        except KeyError:
            return None, None, f"Source repository `{default_repository}` is not registered."
        if default_project["public"] is not True:
            return None, None, f"Source repository `{default_repository}` is not public."
        if default_project.get("runner_enabled") is not True:
            return (
                None,
                None,
                f"Source repository `{default_repository}` is not runner-enabled.",
            )
        return default_project_id, default_repository, None

    project_from_project: dict[str, Any] | None = None
    project_from_repository: dict[str, Any] | None = None
    project_id_from_repository: str | None = None

    if target_project is not None:
        try:
            project_from_project = get_project(project_tree, target_project)
        except (KeyError, ValueError) as exc:
            allowed = ", ".join(
                f"`{project}`" for project in sorted(ALLOWED_TARGET_PROJECTS)
            )
            return (
                None,
                None,
                f"Target project `{target_project}` is not allowlisted. Use {allowed}.",
            )
        if project_from_project["public"] is not True:
            return None, None, f"Target project `{target_project}` is not public."

    if target_repository is not None:
        try:
            project_from_repository = get_project_by_repo(project_tree, target_repository)
            project_id_from_repository = _project_id_for_repo(
                project_tree, target_repository
            )
        except KeyError:
            allowed = ", ".join(
                f"`{repo}`" for repo in sorted(ALLOWED_TARGET_REPOSITORIES)
            )
            return (
                None,
                None,
                f"Target repository `{target_repository}` is not allowlisted. Use {allowed}.",
            )
        if project_from_repository["public"] is not True:
            return None, None, f"Target repository `{target_repository}` is not public."

    if target_project is not None and target_repository is not None:
        if project_from_project != project_from_repository:
            return (
                None,
                None,
                "Target Project and Target Repository resolve to different "
                "PROJECT_TREE entries.",
            )
        return target_project, target_repository, None

    if target_project is not None and project_from_project is not None:
        return target_project, project_from_project["repo"], None

    if project_id_from_repository is not None and target_repository is not None:
        return project_id_from_repository, target_repository, None

    return None, None, "Target project metadata could not be resolved."


def extract_target_repository(body: str) -> tuple[str | None, str | None]:
    _target_project, target_repository, reason = resolve_target_project_metadata(body)
    return target_repository, reason


def _runner_dependency_value_from_body(body: str) -> object:
    task_fields = _shadow_task_block_mapping(body)
    if "depends_on" in task_fields:
        return task_fields["depends_on"]
    metadata = _metadata_before_task(body)
    multiline = _metadata_multiline_value(metadata, "depends_on")
    if multiline is not None:
        return multiline
    field_value = _body_field(metadata, "depends_on")
    if field_value is not None:
        return field_value
    return _metadata_yaml_value(metadata, "depends_on")


def _runner_dependency_field_present(body: str) -> bool:
    if "depends_on" in _shadow_task_block_mapping(body):
        return True
    metadata = _metadata_before_task(body)
    return (
        _metadata_has_field(metadata, "depends_on")
        or _metadata_yaml_value(metadata, "depends_on") is not None
    )


def _runner_dependency_number(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"#?[1-9]\d*", value.strip()):
        return int(value.strip().lstrip("#"))
    return None


def _runner_dependency_ref(value: object) -> str | None:
    if isinstance(value, str) and _safe_target_base_branch_name(value):
        return value
    return None


def _runner_dependency_sha(value: object) -> str | None:
    if isinstance(value, str) and _HEAD_SHA_RE.fullmatch(value) is not None:
        return value.lower()
    return None


def _parse_runner_dependency_item(
    item: object,
) -> tuple[RunnerDependency | None, str | None]:
    if isinstance(item, str):
        match = re.fullmatch(r"#(?P<number>[1-9]\d*)", item.strip())
        if match is None:
            return None, "dependency_malformed"
        return RunnerIssueDependency(int(match.group("number"))), None
    if not isinstance(item, Mapping):
        return None, "dependency_malformed"
    if "issue" in item:
        if set(item) != {"issue"}:
            return None, "dependency_unknown"
        number = _runner_dependency_number(item.get("issue"))
        if number is None:
            return None, "dependency_malformed"
        return RunnerIssueDependency(number), None
    if "pr" in item:
        expected_keys = {"pr", "base", "base_sha", "head", "head_sha"}
        if set(item) != expected_keys:
            return None, "dependency_unknown"
        number = _runner_dependency_number(item.get("pr"))
        base = _runner_dependency_ref(item.get("base"))
        base_sha = _runner_dependency_sha(item.get("base_sha"))
        head = _runner_dependency_ref(item.get("head"))
        head_sha = _runner_dependency_sha(item.get("head_sha"))
        if None in (number, base, base_sha, head, head_sha):
            return None, "dependency_malformed"
        assert number is not None and base is not None and base_sha is not None
        assert head is not None and head_sha is not None
        return RunnerPrDependency(number, base, base_sha, head, head_sha), None
    return None, "dependency_unknown"


def parse_runner_dependencies(
    body: str,
) -> tuple[tuple[RunnerDependency, ...], str | None]:
    value = _runner_dependency_value_from_body(body)
    if value is None:
        if _runner_dependency_field_present(body):
            return (), "dependency_malformed"
        return (), None
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            loaded_value = yaml.safe_load(value)
        except yaml.YAMLError:
            loaded_value = value
        if isinstance(loaded_value, list):
            value = loaded_value
    items: tuple[object, ...]
    if isinstance(value, list):
        items = tuple(value)
    elif isinstance(value, tuple):
        items = value
    elif isinstance(value, str):
        items = tuple(part.strip() for part in value.split(",") if part.strip())
    else:
        return (), "dependency_malformed"
    if not items:
        return (), "dependency_malformed"
    dependencies: list[RunnerDependency] = []
    seen: set[tuple[str, int]] = set()
    for item in items:
        dependency, reason = _parse_runner_dependency_item(item)
        if reason is not None or dependency is None:
            return (), reason or "dependency_malformed"
        identity = (
            "issue" if isinstance(dependency, RunnerIssueDependency) else "pr",
            dependency.number,
        )
        if identity in seen:
            return (), "dependency_malformed"
        seen.add(identity)
        dependencies.append(dependency)
    return tuple(dependencies), None


def extract_runner_task(
    body: str,
    default_repository: str = QUEUE_REPOSITORY,
) -> tuple[RunnerTask | None, str | None]:
    fence_reason = task_fence_block_reason(body)
    if fence_reason is not None:
        return None, fence_reason
    content = extract_task_block(body)
    if content is None:
        return None, None
    metadata = (body or "").split("```task", 1)[0]
    lane, lane_reason = extract_runner_lane(body)
    if lane is None:
        return None, lane_reason
    target_project, target_repository, target_reason = resolve_target_project_metadata(
        body,
        default_repository=default_repository,
    )
    if target_project is None or target_repository is None:
        return None, target_reason
    base, base_sha = _task_base_metadata(body)
    if base is None and base_sha is not None:
        return None, "Base SHA requires Base metadata."
    task_fields = _shadow_task_block_mapping(body)
    dependencies, dependency_reason = parse_runner_dependencies(body)
    if dependency_reason is not None:
        return None, dependency_reason
    return RunnerTask(
        content=content,
        lane=lane,
        has_lane_metadata=(
            _body_field(metadata, "Runner Lane") is not None
            or _body_field(metadata, "Lane") is not None
        ),
        target_project=target_project,
        has_target_project_metadata=(
            _body_field(metadata, "Target Project") is not None
        ),
        target_repository=target_repository,
        has_target_repository_metadata=(
            _target_repository_metadata_field(metadata)[0] is not None
            or _normalize_optional_text(task_fields.get("repo")) is not None
        ),
        base=base,
        base_sha=base_sha,
        dependencies=dependencies,
    ), None


def project_execution_block_reason(task: RunnerTask) -> str | None:
    project = get_project(load_runner_project_tree(), task.target_project)
    execution_modes = project.get("execution_modes") or {}

    if project.get("runner_enabled") is not True:
        return f"Runner is disabled for target project `{task.target_project}`."
    if execution_modes.get("planning_only") is True:
        return (
            f"Target project `{task.target_project}` is planning-only. "
            "Runner will not execute Codex for this project."
        )
    if task.target_repository == QUEUE_REPOSITORY:
        if execution_modes.get("codex_issue_worktree") is True:
            return None
        return (
            f"Target project `{task.target_project}` does not enable "
            "codex issue worktree execution."
        )
    if execution_modes.get("live_cross_repo") is True:
        return (
            "Live cross-repo execution is blocked in this runner stage and "
            "requires a separate PR."
        )
    if execution_modes.get("codex_issue_worktree") is True:
        return None
    return (
        f"Target project `{task.target_project}` does not enable an executable "
        "runner mode."
    )


def extract_runtime_maintenance_task_id(body: str) -> tuple[bool, str | None]:
    mode_found = re.search(
        rf"^\s*Mode:\s*{RUNTIME_MAINTENANCE_MODE}\s*$",
        body or "",
        re.MULTILINE,
    )
    if mode_found is not None:
        task_id = re.search(
            r"^\s*Maintenance Task ID:\s*(?P<task_id>[a-z0-9_]+)\s*$",
            body or "",
            re.MULTILINE,
        )
        return True, task_id.group("task_id") if task_id else None

    modern_mode_found = re.search(
        rf"^\s*Mode:\s*{RUNTIME_MAINTENANCE_MODE}\s*/\s*RUN_NOW\s*$",
        body or "",
        re.MULTILINE,
    )
    if modern_mode_found is None:
        return False, None

    task_content = extract_task_block(body)
    if task_content is None:
        return True, None
    from core.runner_runtime_maintenance_compat import extract_fenced_runtime_maintenance_operation
    return True, extract_fenced_runtime_maintenance_operation(task_content)


def extract_telegram_approved_pr_merge_request(
    body: str,
) -> tuple[bool, TelegramApprovedPrMergeRequest | None, str | None]:
    mode_found = re.search(
        rf"^\s*Mode:\s*{TELEGRAM_APPROVED_PR_MERGE_MODE}\s*$",
        body or "",
        re.MULTILINE,
    )
    if mode_found is None:
        return False, None, None

    repo = _body_field(body, "Repository")
    pr_number = _body_field(body, "Pull Request")
    head_sha = _body_field(body, "Approved Head SHA")
    action = _body_field(body, "Merge Action")
    approval_source = _body_field(body, "Approval Source")
    callback_digest = _body_field(body, "Callback Digest")
    if repo != REPO:
        return True, None, f"Telegram approved merge repository must be `{REPO}`."
    if not isinstance(pr_number, str) or not re.fullmatch(r"[1-9]\d*", pr_number):
        return True, None, "Telegram approved merge pull request is malformed."
    if not isinstance(head_sha, str) or _HEAD_SHA_RE.fullmatch(head_sha) is None:
        return True, None, "Telegram approved merge head SHA is malformed."
    if action != TELEGRAM_APPROVED_PR_MERGE_ACTION:
        return True, None, "Telegram approved merge action must be squash."
    if approval_source != "signed_telegram_callback":
        return True, None, "Telegram approved merge source is not allowlisted."
    if (
        not isinstance(callback_digest, str)
        or _CALLBACK_DIGEST_RE.fullmatch(callback_digest) is None
    ):
        return True, None, "Telegram approved merge callback digest is malformed."
    return (
        True,
        TelegramApprovedPrMergeRequest(
            pr_number=int(pr_number),
            approved_head_sha=head_sha.lower(),
            callback_digest=callback_digest,
        ),
        None,
    )


def _body_field(body: str, field: str) -> str | None:
    match = re.search(
        rf"^\s*{re.escape(field)}:\s*(?P<value>\S(?:.*\S)?)\s*$",
        body or "",
        re.MULTILINE,
    )
    return match.group("value") if match else None


def _metadata_before_task(body: str) -> str:
    return (body or "").split("```task", 1)[0]


def _metadata_yaml_documents(metadata: str) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []
    lines = (metadata or "").splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        if re.fullmatch(r"\s*```\s*(?:yaml|yml)?\s*", line) is None:
            index += 1
            continue
        yaml_lines: list[str] = []
        index += 1
        while index < len(lines) and _FENCE_CLOSE_LINE_RE.match(lines[index]) is None:
            yaml_lines.append(lines[index])
            index += 1
        if index < len(lines):
            index += 1
        try:
            parsed = yaml.safe_load("\n".join(yaml_lines)) if yaml_lines else None
        except yaml.YAMLError:
            continue
        if isinstance(parsed, dict):
            documents.append(parsed)
    return documents


def _metadata_yaml_value(metadata: str, key: str) -> object:
    for document in _metadata_yaml_documents(metadata):
        if key in document:
            return document[key]
    return None


def _metadata_multiline_value(metadata: str, field: str) -> object:
    lines = (metadata or "").splitlines()
    for index, line in enumerate(lines):
        if re.fullmatch(rf"\s*{re.escape(field)}:\s*", line) is None:
            continue
        values: list[str] = []
        for item in lines[index + 1 :]:
            if re.fullmatch(r"\s*```\s*(?:yaml|yml)?\s*", item):
                break
            if re.fullmatch(r"\s*[A-Za-z][A-Za-z0-9 _-]{0,80}:\s*.*", item):
                break
            if not item.strip():
                break
            bullet = re.fullmatch(r"\s*-\s+(?P<value>\S(?:.*\S)?)\s*", item)
            if bullet is not None:
                values.append(bullet.group("value"))
                continue
            values.append(item.strip())
        if values:
            return values
        return ""
    return None


def _body_field_or_yaml_value(body: str, field: str, key: str) -> object:
    metadata = _metadata_before_task(body)
    field_value = _body_field(metadata, field)
    if field_value is None:
        field_value = _body_field(metadata, key)
    if field_value is not None:
        return field_value
    multiline_value = _metadata_multiline_value(metadata, field)
    if multiline_value is None and field != key:
        multiline_value = _metadata_multiline_value(metadata, key)
    if multiline_value is not None:
        return multiline_value
    return _metadata_yaml_value(metadata, key)


def _metadata_has_field(metadata: str, field: str) -> bool:
    return (
        re.search(rf"^\s*{re.escape(field)}\s*:", metadata or "", re.MULTILINE)
        is not None
    )


def _requires_expected_output(metadata: str) -> bool:
    if _metadata_has_field(metadata, "Expected Output") or _metadata_has_field(
        metadata, "expected_output"
    ):
        return True
    if _metadata_yaml_value(metadata, "expected_output") is not None:
        return True
    return any(
        _metadata_has_field(metadata, field)
        for field in (
            "Selected Project",
            "Selected Repository",
            "Target Project",
            "Target Repository",
            "required_changes",
            "allowed_files",
            "risk",
        )
    )


def _body_csv_field(body: str, field: str) -> tuple[str, ...]:
    value = _body_field_or_yaml_value(body, field, field.strip().lower().replace(" ", "_"))
    if value is None:
        return ()
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(item.strip() for item in value if item.strip())
    if not isinstance(value, str):
        return ()
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _expected_output_value(body: str) -> object:
    return _body_field_or_yaml_value(body, "Expected Output", "expected_output")


def code_task_expected_output_block_reason(body: str) -> str | None:
    metadata = _metadata_before_task(body)
    expected_output = _expected_output_value(body)
    if expected_output is None and not _requires_expected_output(metadata):
        return None
    validation = expected_output_validation(expected_output)
    return validation.reason if not validation.accepted else None


def runner_task_route(
    *,
    maintenance_mode: bool,
    maintenance_task_id: str | None,
    merge_mode: bool,
) -> str:
    if maintenance_mode:
        if maintenance_task_id in PUBLISH_ONLY_MAINTENANCE_TASK_IDS:
            return ROUTE_PUBLISH_ONLY
        return ROUTE_RUNTIME_ONLY
    if merge_mode:
        return ROUTE_RUNTIME_ONLY
    return ROUTE_CODE_GENERATION


def _comment_author_login(comment: Mapping[str, Any]) -> str | None:
    author = comment.get("author")
    if isinstance(author, Mapping):
        login = author.get("login")
        if isinstance(login, str):
            return login
    user = comment.get("user")
    if isinstance(user, Mapping):
        login = user.get("login")
        if isinstance(login, str):
            return login
    login = comment.get("author")
    return login if isinstance(login, str) else None


def _comment_id_text(comment: Mapping[str, Any]) -> str | None:
    for key in ("id", "databaseId", "database_id", "comment_id"):
        value = comment.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _normalized_login(value: str | None) -> str | None:
    normalized = (value or "").strip().lower()
    return normalized or None


def _approval_issue_number(value: str | None) -> int | None:
    text = (value or "").strip()
    if text.startswith("#"):
        text = text[1:]
    if not text.isdecimal():
        return None
    return int(text)


def _approval_comment_is_public_safe(body: str) -> bool:
    try:
        validate_public_safe_payload({"approval_comment_body": body})
    except (TypeError, ValueError):
        return False
    return True


def _trusted_comment_route_authority(
    issue_number: int,
    comments: list[dict[str, Any]],
) -> RouteAuthority:
    generic: set[str] = set()
    protected: set[str] = set()
    recovery: set[str] = set()
    trusted_by_kind = {
        ROUTE_APPROVAL_KIND_GENERIC: TRUSTED_GENERIC_APPROVAL_REFERENCES,
        ROUTE_APPROVAL_KIND_PROTECTED: TRUSTED_PROTECTED_APPROVAL_REFERENCES,
        ROUTE_APPROVAL_KIND_RECOVERY: TRUSTED_RECOVERY_APPROVAL_REFERENCES,
    }
    output_by_kind = {
        ROUTE_APPROVAL_KIND_GENERIC: generic,
        ROUTE_APPROVAL_KIND_PROTECTED: protected,
        ROUTE_APPROVAL_KIND_RECOVERY: recovery,
    }
    for comment in comments:
        body = comment.get("body")
        if not isinstance(body, str) or not _approval_comment_is_public_safe(body):
            continue
        fields = {
            name: _body_field(body, name)
            for name in (
                "Repository",
                "Issue",
                "Issue Number",
                "Comment ID",
                "Verified Author",
                "Verified Operator",
                "Owner",
                "Public Safe Body",
                "Approval Kind",
                "Kind",
                "Approval Reference",
                "Operator Approval",
            )
        }
        author = _normalized_login(_comment_author_login(comment))
        verified_author = _normalized_login(fields["Verified Author"])
        verified_operator = _normalized_login(fields["Verified Operator"])
        owner = _normalized_login(fields["Owner"] or QUEUE_REPOSITORY.split("/", 1)[0])
        kind = (fields["Approval Kind"] or fields["Kind"] or "").strip().lower()
        reference = fields["Approval Reference"] or fields["Operator Approval"]
        expected_comment_id = (
            TRUSTED_APPROVAL_COMMENT_IDS_BY_REFERENCE.get(reference or "")
            if isinstance(reference, str)
            else None
        )
        comment_id = _comment_id_text(comment)
        comment_body_id = fields["Comment ID"]
        comment_issue = _approval_issue_number(fields["Issue"] or fields["Issue Number"])
        if fields["Repository"] != REPO:
            continue
        if comment_issue != issue_number:
            continue
        if comment_id is None or comment_body_id != comment_id:
            continue
        if expected_comment_id is None or comment_id != expected_comment_id:
            continue
        if author is None or owner != "alanua":
            continue
        if author != verified_author or verified_author != verified_operator:
            continue
        if fields["Public Safe Body"] != "true":
            continue
        if reference not in trusted_by_kind.get(kind, frozenset()):
            continue
        output_by_kind[kind].add(reference)
    return RouteAuthority(
        generic_references=frozenset(generic),
        protected_references=frozenset(protected),
        recovery_references=frozenset(recovery),
    )


def _issue_approval_reference(body: str) -> str | None:
    reference = _body_field(body, "Approval Reference")
    if reference:
        return reference
    legacy_reference = _body_field(body, "Operator Approval")
    return legacy_reference if legacy_reference else None


def _route_authority_decision(
    *,
    body: str,
    route: str,
    maintenance_task_id: str | None,
    authority: RouteAuthority,
) -> RouteAuthorityDecision:
    reference = _issue_approval_reference(body)
    if maintenance_task_id in RECOVERY_ONLY_MAINTENANCE_TASK_IDS:
        if not reference:
            return RouteAuthorityDecision(
                False, "missing_recovery_approval_reference", ROUTE_APPROVAL_KIND_RECOVERY
            )
        allowed = reference in authority.recovery_references
        return RouteAuthorityDecision(
            allowed,
            None if allowed else "untrusted_recovery_approval_reference",
            ROUTE_APPROVAL_KIND_RECOVERY,
            reference,
        )
    if (
        route == ROUTE_PUBLISH_ONLY
        and maintenance_task_id != INSPECT_ISSUE_WORKTREE_FOR_PUBLISH
    ) or maintenance_task_id in PROTECTED_MAINTENANCE_TASK_IDS:
        if not reference:
            return RouteAuthorityDecision(
                False, "missing_protected_approval_reference", ROUTE_APPROVAL_KIND_PROTECTED
            )
        allowed = reference in authority.protected_references
        return RouteAuthorityDecision(
            allowed,
            None if allowed else "untrusted_protected_approval_reference",
            ROUTE_APPROVAL_KIND_PROTECTED,
            reference,
        )
    if route == ROUTE_CODE_GENERATION and reference:
        allowed = (
            reference in authority.generic_references
            or reference in authority.protected_references
        )
        return RouteAuthorityDecision(
            allowed,
            None if allowed else "untrusted_generic_approval_reference",
            ROUTE_APPROVAL_KIND_GENERIC,
            reference,
        )
    return RouteAuthorityDecision(True)


def route_authority_decision_for_issue(
    *,
    issue_number: int,
    body: str,
    route: str,
    maintenance_task_id: str | None,
    comments: list[dict[str, Any]] | None,
) -> RouteAuthorityDecision:
    requires_authority = (
        (
            route == ROUTE_PUBLISH_ONLY
            and maintenance_task_id != INSPECT_ISSUE_WORKTREE_FOR_PUBLISH
        )
        or maintenance_task_id in PROTECTED_MAINTENANCE_TASK_IDS
        or maintenance_task_id in RECOVERY_ONLY_MAINTENANCE_TASK_IDS
        or (route == ROUTE_CODE_GENERATION and _issue_approval_reference(body) is not None)
    )
    if not requires_authority:
        return RouteAuthorityDecision(True)
    if comments is None:
        return RouteAuthorityDecision(False, "approval_comments_unavailable")
    if not comments:
        return RouteAuthorityDecision(False, "approval_comments_missing")
    authority = _trusted_comment_route_authority(issue_number, comments)
    return _route_authority_decision(
        body=body,
        route=route,
        maintenance_task_id=maintenance_task_id,
        authority=authority,
    )


def trusted_runner_approval_references_for_issue(
    issue_number: int,
    comments: list[dict[str, Any]] | None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if comments is None:
        return (), ()
    authority = _trusted_comment_route_authority(issue_number, comments)
    approved = tuple(
        sorted(
            {
                *authority.generic_references,
                *authority.protected_references,
                *authority.recovery_references,
            }
        )
    )
    protected = tuple(
        sorted({*authority.protected_references, *authority.recovery_references})
    )
    return approved, protected


def runner_mode_decision() -> RunnerModeDecision:
    configured = os.environ.get(RUNNER_MODE_ENV)
    if configured is None:
        return RunnerModeDecision(
            RUNNER_MODE_SHADOW if runner_shadow_mode_enabled() else RUNNER_MODE_OFF
        )
    mode = configured.strip().lower()
    if mode in RUNNER_MODES:
        return RunnerModeDecision(mode)
    return RunnerModeDecision(None, "invalid_runner_mode")


def runner_shadow_mode_enabled() -> bool:
    configured = os.environ.get(RUNNER_SHADOW_MODE_ENV)
    if configured is None:
        return False
    return configured.strip().lower() in {"1", "true", "yes", "on"}


def runner_vnext_registered_queue_intake_enabled() -> bool:
    configured = os.environ.get(RUNNER_VNEXT_MODE_ENV)
    normalized_mode = (configured or RUNNER_MODE_OFF).strip().lower()
    return normalized_mode in VNEXT_MODES and normalized_mode != RUNNER_MODE_OFF


def runner_vnext_authoritative_mode_enabled() -> bool:
    configured = os.environ.get(RUNNER_VNEXT_MODE_ENV)
    return (configured or RUNNER_MODE_OFF).strip().lower() == VNEXT_MODE_AUTHORITATIVE


def runner_vnext_authoritative_green_ready() -> bool:
    return (
        runner_vnext_authoritative_mode_enabled()
        and isinstance(LAST_RUNNER_VNEXT_RECEIPT, dict)
        and LAST_RUNNER_VNEXT_RECEIPT.get("status") == "authoritative_green_ready"
    )


def protected_runner_shadow_compatibility_bindings() -> RunnerShadowCompatibilityBindings:
    maintenance_task_kind_by_id = {
        task_id: SHADOW_MAINTENANCE_TASK_KIND_BY_ID[task_id]
        for task_id in sorted(RUNTIME_MAINTENANCE_TASK_IDS)
        if task_id in SHADOW_MAINTENANCE_TASK_KIND_BY_ID
    }
    maintenance_task_kind_by_id.update(
        {task_id: "publish" for task_id in sorted(PUBLISH_ONLY_MAINTENANCE_TASK_IDS)}
    )
    maintenance_task_kind_by_id[BUILD_AND_LOCAL_OTA_OPERATION] = "repository_maintenance"
    return RunnerShadowCompatibilityBindings(
        legacy_routes=frozenset(
            {
                ROUTE_CODE_GENERATION,
                ROUTE_RUNTIME_ONLY,
                ROUTE_PUBLISH_ONLY,
            }
        ),
        route_task_kind_by_route={
            ROUTE_CODE_GENERATION: "code_edit",
            ROUTE_PUBLISH_ONLY: "publish",
        },
        maintenance_task_kind_by_id=maintenance_task_kind_by_id,
        publish_maintenance_task_ids=frozenset(),
    )


def _shadow_task_block_mapping(body: str) -> Mapping[str, Any]:
    task_block = extract_task_block(body)
    if task_block is None:
        return {}
    try:
        parsed = yaml.safe_load(task_block)
    except yaml.YAMLError:
        return {}
    return parsed if isinstance(parsed, Mapping) else {}


def _shadow_field(
    body: str,
    task_fields: Mapping[str, Any],
    public_field: str,
    typed_key: str,
) -> object:
    if typed_key in task_fields:
        return task_fields[typed_key]
    return _body_field_or_yaml_value(body, public_field, typed_key)


def _shadow_int(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str) and value.isdecimal():
        return int(value)
    return None


def _shadow_csv_or_sequence(value: object) -> tuple[str, ...]:
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(item.strip() for item in value if item.strip())
    if isinstance(value, tuple) and all(isinstance(item, str) for item in value):
        return tuple(item.strip() for item in value if item.strip())
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(",") if part.strip())
    return ()


def _shadow_validation_commands(value: object) -> tuple[tuple[str, ...], ...]:
    if not isinstance(value, list):
        return ()
    commands: list[tuple[str, ...]] = []
    for command in value:
        if not isinstance(command, list) or not all(
            isinstance(part, str) for part in command
        ):
            return ()
        commands.append(tuple(command))
    return tuple(commands)


def normalized_runner_shadow_metadata(
    *,
    issue_number: int,
    issue_body: str,
    route: str,
    maintenance_task_id: str | None,
    runner_task: RunnerTask | None,
    merge_request: TelegramApprovedPrMergeRequest | None,
    trusted_approval_references: tuple[str, ...] = (),
    trusted_protected_approval_references: tuple[str, ...] = (),
) -> dict[str, object]:
    task_fields = _shadow_task_block_mapping(issue_body)
    base_sha = _shadow_field(issue_body, task_fields, "Base SHA", "base_sha")
    allowed_files = _shadow_csv_or_sequence(
        _shadow_field(issue_body, task_fields, "Allowed Files", "allowed_files")
    )
    approval_reference = _shadow_field(
        issue_body,
        task_fields,
        "Approval Reference",
        "approval_reference",
    )
    idempotency_key = _shadow_field(
        issue_body,
        task_fields,
        "Idempotency Key",
        "idempotency_key",
    )
    validation_timeout = _shadow_int(
        _shadow_field(
            issue_body,
            task_fields,
            "Validation Timeout Seconds",
            "validation_timeout_seconds",
        )
    )
    privacy_boundary = _shadow_field(
        issue_body,
        task_fields,
        "Privacy Boundary",
        "privacy_boundary",
    )

    current_head_sha: str | None = None
    pr_number: int | None = None
    publish_mode: str | None = None
    if merge_request is not None:
        current_head_sha = merge_request.approved_head_sha
        pr_number = merge_request.pr_number
        publish_mode = "signed_merge"
    elif maintenance_task_id in PUBLISH_ONLY_MAINTENANCE_TASK_IDS:
        pr_number = _shadow_int(
            _shadow_field(issue_body, task_fields, "PR Number", "pr_number")
        )
        head_sha = _shadow_field(
            issue_body, task_fields, "Current Head SHA", "current_head_sha"
        )
        if isinstance(head_sha, str):
            current_head_sha = head_sha
        publish_mode = "signed_merge"

    return {
        "issue_number": issue_number,
        "legacy_route": (
            ROUTE_RUNTIME_ONLY
            if maintenance_task_id in PUBLISH_ONLY_MAINTENANCE_TASK_IDS
            else route
        ),
        "maintenance_task_id": maintenance_task_id,
        "repo": (
            runner_task.target_repository
            if runner_task is not None
            else (_body_field(issue_body, "Repository") or REPO)
        ),
        "branch": _body_field(issue_body, "Branch") or f"runner/issue-{issue_number}",
        "base_sha": base_sha,
        "allowed_files": allowed_files,
        "privacy_boundary": privacy_boundary,
        "approval_reference": approval_reference,
        "trusted_approval_references": trusted_approval_references,
        "trusted_protected_approval_references": trusted_protected_approval_references,
        "idempotency_key": idempotency_key,
        "validation_timeout_seconds": validation_timeout,
        "requested_capabilities": _shadow_csv_or_sequence(
            _shadow_field(
                issue_body,
                task_fields,
                "Requested Capabilities",
                "requested_capabilities",
            )
        ),
        "forbidden_actions": _shadow_csv_or_sequence(
            _shadow_field(issue_body, task_fields, "Forbidden Actions", "forbidden_actions")
        ),
        "validation_commands": _shadow_validation_commands(
            _shadow_field(
                issue_body,
                task_fields,
                "Validation Commands",
                "validation_commands",
            )
        ),
        "expected_output": _shadow_csv_or_sequence(
            _shadow_field(issue_body, task_fields, "Expected Output", "expected_output")
        ),
        "runner_lane": runner_task.lane.name if runner_task is not None else None,
        "publish_mode": publish_mode,
        "pr_number": pr_number,
        "current_head_sha": current_head_sha,
    }


def evaluate_runner_shadow_hook(
    *,
    issue_number: int,
    issue_body: str,
    route: str,
    maintenance_task_id: str | None,
    runner_task: RunnerTask | None,
    merge_request: TelegramApprovedPrMergeRequest | None,
    trusted_approval_references: tuple[str, ...] = (),
    trusted_protected_approval_references: tuple[str, ...] = (),
) -> RunnerShadowReceipt | None:
    global LAST_RUNNER_SHADOW_RECEIPT
    if not runner_shadow_mode_enabled():
        LAST_RUNNER_SHADOW_RECEIPT = {
            "schema": "skeleton.runner_shadow_receipt.v1",
            "shadow_status": "not_applicable",
            "semantic_route": None,
            "reason_codes": ["SHADOW_MODE_DISABLED"],
            "task_envelope_hash": None,
        }
        return None
    try:
        receipt = evaluate_shadow_from_normalized_metadata(
            normalized_runner_shadow_metadata(
                issue_number=issue_number,
                issue_body=issue_body,
                route=route,
                maintenance_task_id=maintenance_task_id,
                runner_task=runner_task,
                merge_request=merge_request,
                trusted_approval_references=trusted_approval_references,
                trusted_protected_approval_references=trusted_protected_approval_references,
            ),
            protected_runner_shadow_compatibility_bindings(),
        )
    except Exception:
        receipt = blocked_shadow_receipt("SHADOW_EVALUATOR_EXCEPTION")
    LAST_RUNNER_SHADOW_RECEIPT = receipt.to_public_mapping()
    return receipt


def evaluate_runner_vnext_cutover_hook(
    *,
    issue_number: int,
    issue_body: str,
    route: str,
    maintenance_task_id: str | None,
    runner_task: RunnerTask | None,
    merge_request: TelegramApprovedPrMergeRequest | None,
) -> tuple[bool, str | None]:
    global LAST_RUNNER_VNEXT_RECEIPT
    configured_mode = os.environ.get(RUNNER_VNEXT_MODE_ENV)
    normalized_mode = (configured_mode or "off").strip().lower()
    if normalized_mode not in VNEXT_MODES:
        LAST_RUNNER_VNEXT_RECEIPT = {
            "schema": "skeleton.runner_vnext_cutover_bridge.v1",
            "mode": normalized_mode,
            "status": "configuration_blocked",
            "reason_code": "VNEXT_CUTOVER_MODE_INVALID",
            "canary_eligible": False,
            "allow_legacy_execution": False,
            "side_effects_executed": False,
        }
        return False, "VNEXT_CUTOVER_MODE_INVALID"

    if normalized_mode == "off":
        LAST_RUNNER_VNEXT_RECEIPT = {
            "schema": "skeleton.runner_vnext_cutover_bridge.v1",
            "mode": "off",
            "status": "off",
            "reason_code": "VNEXT_CUTOVER_OFF",
            "canary_eligible": False,
            "allow_legacy_execution": True,
            "side_effects_executed": False,
        }
        return True, None

    if runner_task is None:
        LAST_RUNNER_VNEXT_RECEIPT = {
            "schema": "skeleton.runner_vnext_cutover_bridge.v1",
            "mode": normalized_mode,
            "status": "off" if normalized_mode == "off" else "legacy_protected_path",
            "reason_code": (
                "VNEXT_CUTOVER_OFF" if normalized_mode == "off" else "VNEXT_CANARY_NOT_ELIGIBLE"
            ),
            "canary_eligible": False,
            "allow_legacy_execution": True,
            "side_effects_executed": False,
        }
        return True, None

    metadata = normalized_runner_shadow_metadata(
        issue_number=issue_number,
        issue_body=issue_body,
        route=route,
        maintenance_task_id=maintenance_task_id,
        runner_task=runner_task,
        merge_request=merge_request,
    )
    try:
        decision = evaluate_vnext_cutover_bridge(
            configured_mode=configured_mode, normalized_metadata=metadata
        )
    except VNextCutoverBridgeError as exc:
        normalized_mode = (configured_mode or "off").strip().lower()
        allow_legacy = normalized_mode in {"off", "shadow"}
        LAST_RUNNER_VNEXT_RECEIPT = {
            "schema": "skeleton.runner_vnext_cutover_bridge.v1",
            "mode": normalized_mode,
            "status": "shadow_input_invalid" if allow_legacy else "green_canary_block",
            "reason_code": exc.reason_code,
            "canary_eligible": False,
            "allow_legacy_execution": allow_legacy,
            "side_effects_executed": False,
        }
        return allow_legacy, None if allow_legacy else exc.reason_code

    LAST_RUNNER_VNEXT_RECEIPT = decision.to_public_mapping()
    if normalized_mode == VNEXT_MODE_AUTHORITATIVE:
        if decision.status == "authoritative_green_ready":
            return True, None
        if decision.reason_code == "VNEXT_AUTHORITATIVE_NOT_ELIGIBLE":
            return True, None
        return False, decision.reason_code
    if decision.allow_legacy_execution:
        return True, None
    return False, decision.reason_code


class _RunnerVNextTargetVerifier:
    def __init__(self, *, workdir: str) -> None:
        self._workdir = workdir

    def current_ref(self, _handoff: object) -> str:
        return _vnext_git_head_ref(self._workdir)


def _runner_vnext_runtime_config() -> RunnerVNextRuntimeConfig:
    state_root = os.environ.get(RUNNER_VNEXT_STATE_ROOT_ENV)
    ledger = os.environ.get(RUNNER_VNEXT_LEDGER_DB_ENV)
    lease = os.environ.get(RUNNER_VNEXT_LEASE_DB_ENV)
    if not state_root or not ledger or not lease:
        raise RunnerVNextAuthorityError("VNEXT_AUTHORITY_SQLITE_CONFIG_REQUIRED")
    return RunnerVNextRuntimeConfig(
        state_root=state_root,
        ledger_db_path=ledger,
        lease_db_path=lease,
    )


def _runner_vnext_snapshot_reason(reason_code: str) -> RunnerVNextAuthorityError:
    return RunnerVNextAuthorityError(reason_code)


def _runner_vnext_string_tuple(value: object, *, reason_code: str) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(item, str) and item for item in value)
    ):
        raise _runner_vnext_snapshot_reason(reason_code)
    items = tuple(value)
    if len(set(items)) != len(items):
        raise _runner_vnext_snapshot_reason(reason_code)
    return items


def _runner_vnext_snapshot_timestamp(value: object, *, reason_code: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _runner_vnext_snapshot_reason(reason_code)
    return float(value)


def _runner_vnext_external_snapshot_payload() -> Mapping[str, object]:
    raw = os.environ.get(RUNNER_VNEXT_NODE_SNAPSHOT_JSON_ENV)
    if raw is None or not raw.strip():
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_REQUIRED")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_JSON_INVALID") from exc
    if not isinstance(payload, Mapping):
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_OBJECT_REQUIRED")
    keys = frozenset(payload)
    if any(not isinstance(key, str) for key in payload):
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_FIELD_INVALID")
    if keys != _RUNNER_VNEXT_NODE_SNAPSHOT_KEYS:
        if keys - _RUNNER_VNEXT_NODE_SNAPSHOT_KEYS:
            raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_EXTRA_FIELD")
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_MISSING_FIELD")
    return payload


def _runner_vnext_nodes(
    *,
    bound: object,
    now: float,
) -> NodeCapabilityRegistry:
    expected_resources = getattr(getattr(bound, "universal_task"), "target_resources")
    expected_capabilities = getattr(getattr(bound, "universal_task"), "required_capabilities")
    payload = _runner_vnext_external_snapshot_payload()
    if payload["schema"] != RUNNER_VNEXT_NODE_SNAPSHOT_SCHEMA:
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_SCHEMA_INVALID")
    if payload["node_id"] != RUNNER_VNEXT_CODEGEN_NODE_ID:
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_NODE_INVALID")
    generation = payload["generation"]
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 1:
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_GENERATION_INVALID")
    if payload["route_rank"] != RUNNER_VNEXT_CODEGEN_ROUTE_RANK:
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_ROUTE_RANK_INVALID")

    capabilities = _runner_vnext_string_tuple(
        payload["capabilities"], reason_code="VNEXT_NODE_SNAPSHOT_CAPABILITIES_INVALID"
    )
    if (
        capabilities != RUNNER_VNEXT_CODEGEN_CAPABILITIES
        or capabilities != tuple(expected_capabilities)
    ):
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_CAPABILITIES_WIDENED")
    adapters = _runner_vnext_string_tuple(
        payload["supported_adapters"], reason_code="VNEXT_NODE_SNAPSHOT_ADAPTER_INVALID"
    )
    if adapters != ("adapter:repo-codegen",):
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_ADAPTER_INVALID")
    lanes = _runner_vnext_string_tuple(
        payload["supported_lanes"], reason_code="VNEXT_NODE_SNAPSHOT_LANE_INVALID"
    )
    if lanes != (Lane.CODEGEN.name,):
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_LANE_INVALID")
    privacy_classes = _runner_vnext_string_tuple(
        payload["privacy_classes"], reason_code="VNEXT_NODE_SNAPSHOT_PRIVACY_INVALID"
    )
    if privacy_classes != (PrivacyClass.PUBLIC_SAFE.value,):
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_PRIVACY_INVALID")
    resource_patterns = _runner_vnext_string_tuple(
        payload["resource_patterns"], reason_code="VNEXT_NODE_SNAPSHOT_RESOURCE_INVALID"
    )
    if resource_patterns != tuple(expected_resources):
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_RESOURCE_WIDENED")

    observed_at = _runner_vnext_snapshot_timestamp(
        payload["observed_at"], reason_code="VNEXT_NODE_SNAPSHOT_OBSERVED_AT_INVALID"
    )
    expires_at = _runner_vnext_snapshot_timestamp(
        payload["expires_at"], reason_code="VNEXT_NODE_SNAPSHOT_EXPIRES_AT_INVALID"
    )
    if observed_at > now:
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_FROM_FUTURE")
    if expires_at <= observed_at or expires_at <= now:
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_STALE")
    if expires_at - observed_at > RUNNER_VNEXT_NODE_SNAPSHOT_MAX_TTL_SECONDS:
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_TTL_OVERLONG")

    attestation_ref = payload["attestation_ref"]
    if (
        not isinstance(attestation_ref, str)
        or not attestation_ref.startswith("attestation:")
        or not re.fullmatch(r"attestation:[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", attestation_ref)
        or "private" in attestation_ref.lower()
        or "secret" in attestation_ref.lower()
    ):
        raise _runner_vnext_snapshot_reason("VNEXT_NODE_SNAPSHOT_ATTESTATION_INVALID")

    registry = NodeCapabilityRegistry()
    try:
        registry.register(
            NodeCapabilitySnapshot(
                node_id=RUNNER_VNEXT_CODEGEN_NODE_ID,
                generation=generation,
                route_rank=RUNNER_VNEXT_CODEGEN_ROUTE_RANK,
                capabilities=capabilities,
                supported_adapters=adapters,
                supported_lanes=(Lane.CODEGEN,),
                privacy_classes=(PrivacyClass.PUBLIC_SAFE,),
                resource_patterns=resource_patterns,
                observed_at=observed_at,
                expires_at=expires_at,
                attestation_ref=attestation_ref,
            ),
            now=now,
        )
    except Exception as exc:
        reason_code = getattr(exc, "reason_code", "VNEXT_NODE_SNAPSHOT_INVALID")
        raise _runner_vnext_snapshot_reason(str(reason_code)) from exc
    return registry


def _vnext_git_head_ref(workdir: str) -> str:
    code, output = run_command(["git", "rev-parse", "HEAD"], cwd=workdir)
    if code != 0 or _HEAD_SHA_RE.fullmatch(output.strip()) is None:
        raise RunnerVNextAuthorityError("VNEXT_AUTHORITY_TARGET_STATE_UNVERIFIED")
    return f"git:{output.strip().lower()}"


def _vnext_workspace_state_ref(workdir: str) -> str:
    files = changed_files(workdir)
    payload = {
        "head": _vnext_git_head_ref(workdir),
        "changed_files": files,
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return f"workspace:{digest}"


def _vnext_changed_files_tuple(workdir: str) -> tuple[str, ...]:
    return tuple(changed_files(workdir))


def _vnext_run_validation_command(command: tuple[str, ...], workdir: str) -> tuple[int, str]:
    return _run_finalization_validation_command(list(command), cwd=workdir)


def _vnext_classify_codegen_status(output: str, exit_code: int) -> str:
    return classify_codex_task_result(output, exit_code).status


def run_authoritative_vnext_codegen(
    *,
    issue_number: int,
    task_content: str,
    issue_workdir: str,
    metadata: Mapping[str, object],
    legacy_runner_task: RunnerTask,
) -> tuple[int, str]:
    typed_task = runner_task_from_normalized_metadata(metadata, "code_edit")
    if typed_task.repo != legacy_runner_task.target_repository:
        raise RunnerVNextAuthorityError("VNEXT_AUTHORITY_REPOSITORY_MISMATCH")
    now = time.time()
    stores = build_authoritative_stores(_runner_vnext_runtime_config(), clock=time.time)
    try:
        bound = bind_runner_operation(
            runner_task=typed_task,
            route=VNEXT_ROUTE_CODE_GENERATION,
            operation="codegen",
            source_task_ref=f"issue:{issue_number}",
        )
        receipt = authority_receipt_from_bound(
            bound,
            status="bound",
            reason_code="VNEXT_AUTHORITATIVE_BOUND_NOT_EXECUTED",
        )
        if isinstance(LAST_RUNNER_VNEXT_RECEIPT, dict):
            LAST_RUNNER_VNEXT_RECEIPT.update(receipt.to_public_mapping())
        if _vnext_git_head_ref(issue_workdir) != bound.target_state_ref:
            raise RunnerVNextAuthorityError("VNEXT_AUTHORITY_TARGET_STATE_STALE")
        nodes = _runner_vnext_nodes(bound=bound, now=now)
        handoff = prepare_green_authority(
            bound=bound,
            nodes=nodes,
            stores=stores,
            ttl_seconds=float(typed_task.validation_timeout_seconds),
            now=now,
            parent_environment=os.environ,
        )
        grant = grant_green_authority(
            handoff=handoff,
            nodes=nodes,
            stores=stores,
            target_state_verifier=_RunnerVNextTargetVerifier(workdir=issue_workdir),
            now=now,
        )
        backend = PollerMechanicalCodegenBackend(
            task_content=task_content,
            workdir=issue_workdir,
            run_mechanics=run_codex_task,
            changed_files=_vnext_changed_files_tuple,
            run_validation_command=_vnext_run_validation_command,
            workspace_state_ref=_vnext_workspace_state_ref,
            classify_mechanics_status=_vnext_classify_codegen_status,
        )
        execution_receipt = GreenExecutionLifecycle(
            scheduler=stores.scheduler,
            ledger=stores.ledger,
        ).run(
            grant,
            LiveCodegenAdapter(
                runner_task=typed_task,
                source_task_ref=f"issue:{issue_number}",
                backend=backend,
            ),
        )
    finally:
        stores.close()
    public_execution = GreenExecutionLifecycle.public_projection(execution_receipt)
    if isinstance(LAST_RUNNER_VNEXT_RECEIPT, dict):
        LAST_RUNNER_VNEXT_RECEIPT.update({
            "execution_authorized": True,
            "side_effects_executed": True,
            "allow_legacy_mechanical_shell": False,
            "green_execution": public_execution,
        })
    if execution_receipt.terminal_status != "COMPLETED":
        return 1, f"BLOCKED: vNext authoritative codegen failed: {execution_receipt.reason_code}"
    return 0, (
        "RESULT: DONE\n"
        "vnext_authoritative_codegen=completed\n"
        f"vnext_touched_resource_count={len(execution_receipt.touched_resource_refs)}"
    )


def _universal_runner_receipt(
    status: str,
    semantic_route: str | None,
    reason_codes: tuple[str, ...],
    task_hash: str | None,
) -> RunnerShadowReceipt:
    return RunnerShadowReceipt(
        schema="skeleton.runner_shadow_receipt.v1",
        shadow_status=status,
        semantic_route=semantic_route,
        reason_codes=tuple(sorted(set(reason_codes))),
        task_envelope_hash=task_hash,
    )


def _universal_runner_noop_executor(_task: Any) -> None:
    return None


def build_universal_runner_executor_registry(
    *,
    task_content: str = "",
    issue_workdir: str = "",
    issue_body: str = "",
    coordinator_workdir: str = "",
    runner_task: RunnerTask | None = None,
) -> RunnerExecutorRegistry:
    compatibility = protected_runner_shadow_compatibility_bindings()

    def code_edit_handler(_task: Any) -> tuple[int, str]:
        return run_codex_task(task_content, issue_workdir, runner_task)

    def maintenance_handler(task: Any) -> str:
        lavalamp_task = _lavalamp_build_and_local_ota_task_from_issue(task, issue_body)
        if lavalamp_task is not None:
            code, output = RepositoryMaintenanceExecutor().execute(lavalamp_task)
            if code != 0:
                raise RunnerExecutorError(
                    "LAVALAMP_REPOSITORY_MAINTENANCE_EXECUTOR_FAILED",
                    "deterministic Lavalamp executor returned a non-zero code",
                )
            return output
        payload = getattr(task, "payload", {})
        maintenance_task_id = (
            payload.get("maintenance_task_id") if isinstance(payload, Mapping) else None
        )
        if not isinstance(maintenance_task_id, str) or not maintenance_task_id:
            raise RunnerExecutorError(
                "EXECUTOR_MAINTENANCE_TASK_ID_MISSING",
                "typed maintenance executor requires a maintenance task id",
            )
        return dispatch_runtime_maintenance_task(
            maintenance_task_id,
            coordinator_workdir or issue_workdir,
            issue_body,
        )

    executors = []
    for task_kind in compatibility.registered_task_kinds:
        handler = (
            code_edit_handler
            if task_kind == "code_edit"
            else maintenance_handler
        )
        executors.append(
            CallableRunnerExecutor(
                task_kind=task_kind,
                handler=handler,
                required_capabilities=tuple(
                    sorted(ROUTE_REQUIRED_CAPABILITIES[task_kind])
                ),
            )
        )
    return RunnerExecutorRegistry(executors)


def _lavalamp_build_and_local_ota_task_from_issue(
    task: Any,
    issue_body: str,
) -> RunnerTask | None:
    if not isinstance(task, CoreRunnerTask) or task.task_kind != "repository_maintenance":
        return None
    operation = _body_field_or_yaml_value(issue_body, "Operation", "operation")
    if operation != BUILD_AND_LOCAL_OTA_OPERATION:
        return None
    payload = {
        "operation": operation,
        "project": _body_field_or_yaml_value(issue_body, "Project", "project"),
        "repository": _body_field_or_yaml_value(issue_body, "Repository", "repository"),
        "source_branch": _body_field_or_yaml_value(issue_body, "Source Branch", "source_branch"),
        "source_sha": _body_field_or_yaml_value(issue_body, "Source SHA", "source_sha"),
        "wled_commit": _body_field_or_yaml_value(issue_body, "WLED Commit", "wled_commit"),
        "environment": _body_field_or_yaml_value(issue_body, "Environment", "environment"),
        "artifact_root": _body_field_or_yaml_value(issue_body, "Artifact Root", "artifact_root"),
        "relay": _body_field_or_yaml_value(issue_body, "Relay", "relay"),
        "target": _body_field_or_yaml_value(issue_body, "Target", "target"),
        "approval_reference": _body_field_or_yaml_value(
            issue_body, "Approval Reference", "approval_reference"
        ),
        "idempotency_key": _body_field_or_yaml_value(issue_body, "Idempotency Key", "idempotency_key"),
        "required_effects": list(
            _lavalamp_sequence(
                _body_field_or_yaml_value(issue_body, "Required Effects", "required_effects")
            )
        ),
    }
    if payload == {
        "operation": BUILD_AND_LOCAL_OTA_OPERATION,
        "project": "lavalamp",
        "repository": LAVALAMP_REPOSITORY,
        "source_branch": LAVALAMP_SOURCE_BRANCH,
        "source_sha": LAVALAMP_SOURCE_SHA,
        "wled_commit": LAVALAMP_WLED_SHA,
        "environment": LAVALAMP_PLATFORMIO_ENV,
        "artifact_root": str(LAVALAMP_ARTIFACT_ROOT),
        "relay": LAVALAMP_RELAY,
        "target": LAVALAMP_TARGET,
        "approval_reference": LAVALAMP_APPROVAL_REFERENCE,
        "idempotency_key": LAVALAMP_IDEMPOTENCY_KEY,
        "required_effects": list(LAVALAMP_REQUIRED_EFFECTS),
    }:
        return CoreRunnerTask.from_mapping(
            {
                **task.to_mapping(),
                "repo": LAVALAMP_REPOSITORY,
                "branch": LAVALAMP_SOURCE_BRANCH,
                "base_sha": LAVALAMP_SOURCE_SHA,
                "payload": payload,
                "allowed_files": ["firmware.bin", "manifest.json"],
                "approval_reference": LAVALAMP_APPROVAL_REFERENCE,
                "idempotency_key": LAVALAMP_IDEMPOTENCY_KEY,
            }
        )
    return CoreRunnerTask.from_mapping({**task.to_mapping(), "payload": payload})


def _runtime_maintenance_runner_task(task_id: str, issue_body: str) -> CoreRunnerTask:
    return CoreRunnerTask.from_mapping(
        {
            "schema": "skeleton.runner_task.v1",
            "repo": _body_field_or_yaml_value(issue_body, "Repository", "repository") or REPO,
            "branch": _body_field_or_yaml_value(issue_body, "Source Branch", "source_branch")
            or _body_field_or_yaml_value(issue_body, "Branch", "branch")
            or "main",
            "base_sha": _body_field_or_yaml_value(issue_body, "Source SHA", "source_sha")
            or _body_field_or_yaml_value(issue_body, "Base SHA", "base_sha")
            or ("0" * 40),
            "task_kind": "repository_maintenance",
            "payload": {"maintenance_task_id": task_id},
            "requested_capabilities": list(
                _lavalamp_sequence(
                    _body_field_or_yaml_value(
                        issue_body, "Requested Capabilities", "requested_capabilities"
                    )
                )
                or ("repository_maintenance", "repository_read", "test_execution")
            ),
            "allowed_files": list(
                _lavalamp_sequence(
                    _body_field_or_yaml_value(issue_body, "Allowed Files", "allowed_files")
                )
                or ("firmware.bin", "manifest.json")
            ),
            "forbidden_actions": list(
                _lavalamp_sequence(
                    _body_field_or_yaml_value(issue_body, "Forbidden Actions", "forbidden_actions")
                )
                or ("no live firmware build in source validation",)
            ),
            "validation_commands": [["python3", "-m", "pytest", "-q"]],
            "validation_timeout_seconds": int(
                _body_field_or_yaml_value(
                    issue_body,
                    "Validation Timeout Seconds",
                    "validation_timeout_seconds",
                )
                or 900
            ),
            "expected_output": list(
                _lavalamp_sequence(
                    _body_field_or_yaml_value(issue_body, "Expected Output", "expected_output")
                )
                or ("deterministic lavalamp executor",)
            ),
            "privacy_boundary": _body_field_or_yaml_value(
                issue_body, "Privacy Boundary", "privacy_boundary"
            )
            or "PUBLIC_SAFE_REPOSITORY_ONLY",
            "approval_reference": _body_field_or_yaml_value(
                issue_body, "Approval Reference", "approval_reference"
            )
            or "MISSING_APPROVAL",
            "idempotency_key": _body_field_or_yaml_value(
                issue_body, "Idempotency Key", "idempotency_key"
            )
            or "missing-idempotency-key",
        }
    )


def _lavalamp_sequence(value: object) -> tuple[str, ...]:
    return tuple(item[2:].strip() if item.startswith("- ") else item for item in _shadow_csv_or_sequence(value))


def evaluate_universal_runner_gate(
    *,
    issue_number: int,
    issue_body: str,
    route: str,
    maintenance_task_id: str | None,
    runner_task: RunnerTask | None,
    merge_request: TelegramApprovedPrMergeRequest | None,
    trusted_approval_references: tuple[str, ...],
    trusted_protected_approval_references: tuple[str, ...],
    registry: RunnerExecutorRegistry | None = None,
) -> UniversalRunnerGateResult:
    compatibility = protected_runner_shadow_compatibility_bindings()
    metadata = normalized_runner_shadow_metadata(
        issue_number=issue_number,
        issue_body=issue_body,
        route=route,
        maintenance_task_id=maintenance_task_id,
        runner_task=runner_task,
        merge_request=merge_request,
        trusted_approval_references=trusted_approval_references,
        trusted_protected_approval_references=trusted_protected_approval_references,
    )
    try:
        task = runner_task_from_normalized_metadata(metadata, None, compatibility)
    except Exception as exc:
        reason = getattr(exc, "reason_code", "UNIVERSAL_RUNNER_VALIDATION_FAILED")
        receipt = _universal_runner_receipt("blocked", None, (reason,), None)
        return UniversalRunnerGateResult(receipt, None, None)

    task_hash = task_envelope_hash(task)
    try:
        active_registry = registry or build_universal_runner_executor_registry()
        registry_reasons = registry_parity_reason_codes(
            active_registry, task, compatibility
        )
    except RunnerExecutorError as exc:
        receipt = _universal_runner_receipt(
            "blocked", task.task_kind, (exc.reason_code,), task_hash
        )
        return UniversalRunnerGateResult(receipt, task, None)
    except Exception:
        receipt = _universal_runner_receipt(
            "blocked", task.task_kind, ("UNIVERSAL_RUNNER_REGISTRY_FAILED",), task_hash
        )
        return UniversalRunnerGateResult(receipt, task, None)
    if registry_reasons:
        receipt = _universal_runner_receipt(
            "blocked", task.task_kind, registry_reasons, task_hash
        )
        return UniversalRunnerGateResult(receipt, task, active_registry)

    gate_decision = RunnerGate(
        registered_repositories=ALLOWED_TARGET_REPOSITORIES
    ).evaluate(
        task,
        gate_context_from_metadata(metadata, task, active_registry),
    )
    receipt = _universal_runner_receipt(
        UNIVERSAL_RUNNER_ALLOWED_STATUS if gate_decision.allowed else "blocked",
        task.task_kind,
        gate_decision.reason_codes,
        task_hash,
    )
    return UniversalRunnerGateResult(receipt, task, active_registry)


def retry_condition_for_issue(
    body: str,
    route: str,
    maintenance_task_id: str | None,
    blocker_reason: str | None = None,
) -> RetryCondition:
    return RetryCondition(
        route=route,
        maintenance_task_id=maintenance_task_id,
        allowed_files=_body_csv_field(body, "Allowed Files"),
        expected_output=json.dumps(_expected_output_value(body), sort_keys=True),
        dependency_state=_body_field(body, "Dependency State"),
        blocker_reason=blocker_reason,
    )


def has_runner_task_body(body: str) -> bool:
    maintenance_mode, _task_id = extract_runtime_maintenance_task_id(body)
    merge_mode, _request, _reason = extract_telegram_approved_pr_merge_request(body)
    return extract_task_block(body) is not None or maintenance_mode or merge_mode


def build_codex_task_prompt(
    task_content: str, workdir: str, task: RunnerTask | None = None
) -> str:
    selected_project_context = ""
    if task is not None:
        selected_project_context = (
            f"Selected Project: {task.target_project}\n"
            f"Selected Repository: {task.target_repository}\n\n"
        )
    publication_contract = (
        "Publication contract:\n"
        "- Do not run git add, git commit, git push, gh, or create a PR.\n"
        "- Git metadata may be read-only inside the Codex sandbox; this is "
        "expected and is not a blocker.\n"
        "- Edit only allowed files and run the requested validation.\n"
        "- On successful edits and validation, return RESULT: DONE and leave "
        "changes in the issue workspace for the parent Runner.\n"
        "- Report BLOCKED only for an actual inability to edit or validate the "
        "requested deliverable, never for commit, push, or PR inability.\n\n"
    )
    return (
        "Runner assigned this task to the issue worktree at:\n"
        f"{workdir}\n\n"
        "Edit files only inside that issue worktree. Do not create or use a separate "
        "clone, checkout, or worktree for task output.\n\n"
        f"{selected_project_context}"
        f"{publication_contract}"
        f"{task_content}"
    )


def selected_codex_model() -> str | None:
    model = os.environ.get(CODEX_MODEL_ENV)
    if model is None:
        return None
    model = model.strip()
    if not model:
        return None
    if _SAFE_CODEX_MODEL_RE.fullmatch(model) is None:
        raise ValueError("Configured Codex model contains unsupported characters.")
    if (
        model == "gpt-5.6-sol"
        and selected_primary_codex_auth_mode() == CODEX_AUTH_MODE_CHATGPT
    ):
        return "gpt-6.1-sol"
    return model


def codex_exec_command(
    task_content: str, workdir: str, task: RunnerTask | None = None
) -> list[str]:
    command = [
        "codex",
        "exec",
        "--sandbox",
        "workspace-write",
    ]
    model = selected_codex_model()
    if model is not None:
        command.extend(["--model", model])
    command.extend(
        [
            "--cd",
            workdir,
            build_codex_task_prompt(task_content, workdir, task),
        ]
    )
    return command


def private_memory_bootstrap_request(
    task_content: str, workdir: str, task: RunnerTask | None = None
) -> dict[str, object] | None:
    if os.environ.get(RUNNER_PRIVATE_MEMORY_REQUIRED_ENV) != "1":
        return None
    private_root = os.environ.get(RUNNER_PRIVATE_MEMORY_ROOT_ENV)
    refs = [
        item.strip()
        for item in os.environ.get(RUNNER_PRIVATE_MEMORY_REFS_ENV, "").split(",")
        if item.strip()
    ]
    if not private_root or not refs:
        raise RunnerPrivateMemoryConfigError("PRIVATE_MEMORY_STORAGE_REQUIRED")
    repository = task.target_repository if task is not None else QUEUE_REPOSITORY
    branch = _actual_bounded_git_branch(workdir)
    configured_branch = os.environ.get(RUNNER_BRANCH_ENV)
    if configured_branch is not None and configured_branch.strip() and configured_branch.strip() != branch:
        raise RunnerPrivateMemoryConfigError("EXACT_SCOPE_INVALID")
    project_id = task.target_project if task is not None else "skeleton"
    return {
        "schema": MEMORY_BOOTSTRAP_REQUEST_SCHEMA,
        "mandatory": True,
        "private_root": private_root,
        "scope": {
            "project_id": "skeleton",
            "dataset_id": os.environ.get(RUNNER_PRIVATE_MEMORY_DATASET_ENV, project_id),
            "repository": repository,
            "branch": branch,
            "task_transition_hash": task_transition_hash(task_content),
        },
        "canonical_refs": refs,
        "query": "summary",
        "repository_root": str(ROOT),
        "worktree_root": workdir,
    }


def _actual_bounded_git_branch(workdir: str) -> str:
    code, output = run_command(["git", "branch", "--show-current"], cwd=workdir)
    if code != 0:
        raise RunnerPrivateMemoryConfigError("EXACT_SCOPE_REQUIRED")
    branch = output.strip()
    if not branch or len(branch) > 160:
        raise RunnerPrivateMemoryConfigError("EXACT_SCOPE_INVALID")
    if branch.startswith(("/", "~")) or "\\" in branch or ".." in branch or "*" in branch:
        raise RunnerPrivateMemoryConfigError("EXACT_SCOPE_INVALID")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,159}", branch) is None:
        raise RunnerPrivateMemoryConfigError("EXACT_SCOPE_INVALID")
    return branch


def _bootstrap_blocked_output(reason_code: str) -> str:
    return "RESULT: BLOCKED\n" + json.dumps(
        {
            "schema": "skeleton.memory_bootstrap.runner_block.v1",
            "status": "BLOCKED",
            "reason_codes": [reason_code],
            "aggregate_counts": {
                "canonical_count": 0,
                "semantic_count": 0,
                "graph_count": 0,
            },
        },
        sort_keys=True,
    )


def _bootstrap_receipt_output(receipt: Mapping[str, object]) -> str:
    public_receipt = {key: value for key, value in receipt.items() if key != "safe_output"}
    status = "DONE" if receipt.get("status") == "DONE" else "BLOCKED"
    return f"RESULT: {status}\n" + json.dumps(public_receipt, sort_keys=True)


def _codex_executor(argv: list[str], stdin_text: str, env: Mapping[str, str]) -> tuple[int, str]:
    child_environment = {
        **os.environ,
        **{key: value for key, value in env.items() if isinstance(value, str)},
    }
    try:
        prepared_environment = prepare_primary_codex_environment(child_environment)
    except RegisteredCredentialRuntimeError:
        return 1, _primary_codex_credential_blocked_output()
    token = _RUN_COMMAND_ENV_OVERRIDE.set(prepared_environment)
    try:
        command = list(argv)
        model = selected_codex_model()
        if model is not None and "--model" not in command:
            command[3:3] = ["--model", model]
        command.append("-")
        try:
            return run_command(
                command,
                cwd=command[command.index("--cd") + 1],
                input=stdin_text,
                timeout=RUNNER_CODEX_PRIMARY_CODEGEN_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return 1, _primary_codex_codegen_timeout_output()
    finally:
        _RUN_COMMAND_ENV_OVERRIDE.reset(token)


def _primary_codex_codegen_timeout_output() -> str:
    return (
        "RESULT: BLOCKED\n"
        "SKELETON_CODEGEN_PRIMARY_FAILURE=PRIMARY_CODEGEN_TIMEOUT\n"
        f"primary_codegen_timeout_seconds={RUNNER_CODEX_PRIMARY_CODEGEN_TIMEOUT_SECONDS}\n"
        "retained_worktree_status=preserved_for_operator_review\n"
    )


def _primary_codex_credential_blocked_output() -> str:
    return (
        "RESULT: BLOCKED\n"
        "SKELETON_CODEGEN_PRIMARY_FAILURE=PRIMARY_API_CREDENTIAL_UNAVAILABLE\n"
    )


def run_codex_task(
    task_content: str, workdir: str, task: RunnerTask | None = None
) -> tuple[int, str]:
    try:
        bootstrap_request = private_memory_bootstrap_request(task_content, workdir, task)
    except RunnerPrivateMemoryConfigError as exc:
        return 0, _bootstrap_blocked_output(exc.reason_code)
    if bootstrap_request is not None:
        try:
            receipt = MemoryBootstrap.from_request(bootstrap_request).execute(
                task_body=build_codex_task_prompt(task_content, workdir, task),
                executor=_codex_executor,
            )
        except (MemoryBootstrapError, MemoryScopeResolutionError, RunnerPrivateMemoryConfigError) as exc:
            reason_code = getattr(exc, "reason_code", "MEMORY_CONFIGURATION_REQUIRED")
            return 0, _bootstrap_blocked_output(str(reason_code))
        if receipt.get("status") == "DONE" and isinstance(receipt.get("safe_output"), str):
            return 0, str(receipt["safe_output"])
        return 0, _bootstrap_receipt_output(receipt)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", prefix="runnerjob-", delete=True
    ) as task_file:
        task_file.write(task_content)
        task_file.flush()
        codex_command = codex_exec_command(task_content, workdir, task)
        try:
            codegen_state_dir = _codegen_bookkeeping_dir(workdir)
            _write_codegen_manifest(codegen_state_dir, workdir)
        except RuntimeError as exc:
            return 1, _codegen_manifest_blocked_output(str(exc))
        try:
            primary_environment = prepare_primary_codex_environment(os.environ)
        except RegisteredCredentialRuntimeError:
            return 1, _primary_codex_credential_blocked_output()
        base_codegen_environment = _codegen_environment_with_bookkeeping(
            primary_environment, codegen_state_dir
        )
        token = _RUN_COMMAND_ENV_OVERRIDE.set(base_codegen_environment)
        try:
            codex_code, codex_output = run_command(
                codex_command,
                cwd=workdir,
                observe_process_spawn=True,
            )
        except subprocess.TimeoutExpired:
            codex_code, codex_output = 1, _primary_codex_codegen_timeout_output()
        finally:
            _RUN_COMMAND_ENV_OVERRIDE.reset(token)
        try:
            _write_codegen_manifest(codegen_state_dir, workdir)
        except RuntimeError as exc:
            return 1, _codegen_manifest_blocked_output(str(exc))

        # API-route activation is terminal: never silently hand its failure to the
        # historical OpenRouter-backed secondary route.
        if "OPENAI_API_KEY" in base_codegen_environment:
            return codex_code, codex_output
        if not codex_failure_allows_secondary(codex_code, codex_output):
            return codex_code, codex_output
        if not task_contract_allows_cloud_secondary(task_content):
            return codex_code, codex_output

        handoff_status_code, handoff_status_output = run_command(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=workdir,
        )
        if handoff_status_code != 0 or handoff_status_output.strip():
            return (
                1,
                codex_output
                + "\nSKELETON_CODEGEN_SECONDARY_FAILURE=PRIMARY_LEFT_WORKTREE_DIRTY\n",
            )

        try:
            secondary_route = select_openhands_secondary_route()
            openhands_environment, route_receipt = prepare_openhands_secondary_environment(
                authority_environment=os.environ,
                base_environment=base_codegen_environment,
                route=secondary_route,
            )
        except CodegenRouteError:
            return codex_code, codex_output

        openhands_bin = shutil.which(
            "openhands", path=openhands_environment.get("PATH")
        )
        if openhands_bin is None:
            return codex_code, codex_output

        token = _RUN_COMMAND_ENV_OVERRIDE.set(openhands_environment)
        try:
            openhands_code, openhands_output = run_command(
                openhands_secondary_command(
                    task_content, executable=openhands_bin
                ),
                cwd=workdir,
                timeout=secondary_route.binding.timeout_seconds,
            )
        except (OSError, subprocess.SubprocessError):
            return codex_code, codex_output
        finally:
            _RUN_COMMAND_ENV_OVERRIDE.reset(token)

        route_marker = (
            "SKELETON_CODEGEN_EXECUTOR=openhands\n"
            f"SKELETON_CODEGEN_MODEL={route_receipt['model_id']}\n"
            f"SKELETON_CODEGEN_BINDING={route_receipt['binding_id']}\n"
            f"SKELETON_CODEGEN_LEASE={route_receipt['lease_hash']}\n"
            "SKELETON_CODEGEN_PRIMARY_FAILURE=quota_or_provider_outage\n"
        )
        if openhands_code != 0:
            return openhands_code, route_marker + openhands_output

        status_code, status_output = run_command(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=workdir,
        )
        if status_code != 0 or not status_output.strip():
            return (
                1,
                route_marker
                + "SKELETON_CODEGEN_SECONDARY_FAILURE=DELIVERABLE_MISSING\n"
                + openhands_output,
            )
        return 0, route_marker + openhands_output


def _current_queue_repository() -> str:
    return _CURRENT_QUEUE_REPOSITORY.get()


def post_issue_comment(
    issue_number: int, body: str, repository: str | None = None
) -> None:
    body = sanitize_public_report(body)
    queue_repository = repository or _current_queue_repository()
    code, output = run_command(
        [
            "gh",
            "issue",
            "comment",
            str(issue_number),
            "--repo",
            queue_repository,
            "--body",
            truncate_comment(body),
        ]
    )
    if code != 0:
        if _is_graphql_rate_limit_error(output):
            _post_issue_comment_via_rest(issue_number, body, queue_repository)
            return
        raise RuntimeError(f"gh issue comment failed:\n{output}")


def get_issue_comments(
    issue: dict[str, Any], repository: str | None = None
) -> list[dict[str, Any]] | None:
    comments = issue.get("comments")
    if isinstance(comments, list):
        return [comment for comment in comments if isinstance(comment, dict)]
    issue_number = int(issue["number"])
    queue_repository = repository or _current_queue_repository()
    if not (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
        # gh issue list supplies a URL but no comment count. CLI authentication
        # can still read the history, including a previous automatic retry.
        if (isinstance(comments, int) and comments > 0) or (
            comments is None and issue.get("url")
        ):
            return _issue_comments_via_rest(issue_number, queue_repository)
        return []
    code, output = run_command(
        [
            "gh",
            "issue",
            "view",
            str(issue_number),
            "--repo",
            queue_repository,
            "--json",
            "comments",
        ]
    )
    if code != 0:
        if _is_graphql_rate_limit_error(output):
            return _issue_comments_via_rest(issue_number, queue_repository)
        return None
    try:
        parsed = json.loads(output or "{}")
    except json.JSONDecodeError:
        return None
    parsed_comments = parsed.get("comments") if isinstance(parsed, dict) else None
    if not isinstance(parsed_comments, list):
        return None
    return [comment for comment in parsed_comments if isinstance(comment, dict)]


def get_recoverable_blocked_issue_comments(
    issue: Mapping[str, Any], repository: str | None = None
) -> list[dict[str, Any]] | None:
    comments = issue.get("comments")
    if isinstance(comments, list):
        return [comment for comment in comments if isinstance(comment, dict)]
    if isinstance(comments, int) and comments <= 0:
        return []
    issue_number = int(issue["number"])
    queue_repository = repository or _current_queue_repository()
    code, output = run_command(
        [
            "gh",
            "issue",
            "view",
            str(issue_number),
            "--repo",
            queue_repository,
            "--json",
            "comments",
        ]
    )
    if code != 0:
        if _is_graphql_rate_limit_error(output):
            return _issue_comments_via_rest(issue_number, queue_repository)
        return None
    try:
        parsed = json.loads(output or "{}")
    except json.JSONDecodeError:
        return None
    parsed_comments = parsed.get("comments") if isinstance(parsed, dict) else None
    if not isinstance(parsed_comments, list):
        return None
    return [comment for comment in parsed_comments if isinstance(comment, dict)]

def repeated_blocker_report(decision: RetryDecision) -> str:
    next_action = decision.next_required_action or "DIAGNOSE"
    return (
        "NEEDS_OPERATOR: Runner retry policy blocked repeated execution.\n\n"
        "status=NEEDS_OPERATOR\n"
        f"route={decision.route}\n"
        f"retry_decision={decision.retry_decision}\n"
        f"retry_attempt={decision.retry_attempt}\n"
        f"blocker_signature={decision.blocker_signature}\n"
        f"changed_condition={str(decision.changed_condition).lower()}\n"
        f"override_used={str(decision.override_used).lower()}\n"
        f"next_required_action={next_action}\n"
        "reason=repeated_blocker"
    )


def unverifiable_retry_history_report(decision: RetryDecision) -> str:
    return (
        "NEEDS_OPERATOR: Runner retry policy could not verify prior Runner history.\n\n"
        "status=NEEDS_OPERATOR\n"
        f"route={decision.route}\n"
        f"retry_decision={NEEDS_OPERATOR}\n"
        f"retry_attempt={decision.retry_attempt}\n"
        f"blocker_signature={decision.blocker_signature}\n"
        f"changed_condition={str(decision.changed_condition).lower()}\n"
        f"override_used={str(decision.override_used).lower()}\n"
        "next_required_action=DIAGNOSE\n"
        "reason=prior_runner_history_unverifiable"
    )


def get_issue_labels(issue_number: int, repository: str | None = None) -> frozenset[str]:
    queue_repository = repository or _current_queue_repository()
    code, output = run_command(
        [
            "gh",
            "issue",
            "view",
            str(issue_number),
            "--repo",
            queue_repository,
            "--json",
            "labels",
        ]
    )
    if code != 0:
        if _is_graphql_rate_limit_error(output):
            return _issue_labels_via_rest(issue_number, queue_repository)
        raise RuntimeError(f"gh issue label view failed:\n{output}")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("gh issue label view returned non-object JSON")
    return _issue_label_names(parsed)


def set_issue_label(
    issue_number: int, remove: str, add: str, repository: str | None = None
) -> None:
    queue_repository = repository or _current_queue_repository()
    if add in TERMINAL_RUNNER_LABELS and (
        remove == LABEL_RUNNING or add == LABEL_BLOCKED
    ):
        remove_labels = set(
            get_issue_labels(issue_number, queue_repository) & ACTIVE_EXECUTION_LABELS
        )
    else:
        remove_labels = {remove}
    remove_labels.discard(add)

    command = [
        "gh",
        "issue",
        "edit",
        str(issue_number),
        "--repo",
        queue_repository,
    ]
    for label in sorted(remove_labels):
        command.extend(["--remove-label", label])
    command.extend(["--add-label", add])

    code, output = run_command(command)
    if code != 0:
        if _is_graphql_rate_limit_error(output):
            _set_issue_label_via_rest(
                issue_number, remove_labels, add, queue_repository
            )
            return
        raise RuntimeError(f"gh issue edit failed:\n{output}")


def hold_issue_for_dependency(
    issue_number: int,
    reason: str,
    *,
    remove_label: str = LABEL_READY,
    runner_task: RunnerTask | None = None,
) -> None:
    report = report_runner_lane(
        "BLOCKED: Runner dependency gate held pickup.\n\n"
        f"reason={reason}\n"
        "issue_state=waiting_dependency\n"
        "terminal_block=false",
        runner_task,
    )
    warning = record_runner_executor_result(
        issue_number,
        runner_task.target_project if runner_task is not None else "skeleton",
        "WAITING_DEPENDENCY",
        "WAITING_DEPENDENCY",
        "codex" if runner_task is not None else None,
        report,
    )
    post_issue_comment(issue_number, append_memory_warning(report, warning))
    set_issue_label(issue_number, remove_label, LABEL_WAITING_DEPENDENCY)


def _live_issue_dependency_state(repository: str, issue_number: int) -> dict[str, Any]:
    code, output = run_command(
        [
            "gh",
            "issue",
            "view",
            str(issue_number),
            "--repo",
            repository,
            "--json",
            "number,body,state,closed,labels",
        ]
    )
    if code != 0:
        raise RuntimeError("issue_dependency_unresolved")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("issue_dependency_malformed")
    return parsed


def _live_pr_dependency_state(repository: str, pr_number: int) -> dict[str, Any]:
    code, output = run_command(
        [
            "gh",
            "pr",
            "view",
            str(pr_number),
            "--repo",
            repository,
            "--json",
            (
                "number,state,mergedAt,baseRefName,baseRefOid,headRefName,"
                "headRefOid"
            ),
        ]
    )
    if code == 0:
        try:
            parsed = json.loads(output or "{}")
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            return parsed

    try:
        state, _source = _get_pr_branch_validation_state(repository, pr_number)
    except RuntimeError as exc:
        raise RuntimeError("pr_dependency_unresolved") from exc
    if state.get("state") == "MERGED":
        state = {**state, "mergedAt": "verified_via_rest"}
    return state


def _issue_dependency_hold_reason(
    repository: str,
    dependency: RunnerIssueDependency,
    *,
    root_issue_number: int,
    seen: frozenset[int],
) -> str | None:
    if dependency.number in seen:
        return "dependency_cycle"
    try:
        state = _live_issue_dependency_state(repository, dependency.number)
    except (RuntimeError, json.JSONDecodeError) as exc:
        return str(exc) or "issue_dependency_unresolved"
    labels = _issue_label_names(state)
    terminal = labels & TERMINAL_RUNNER_LABELS
    active = labels & ACTIVE_EXECUTION_LABELS
    if LABEL_DONE in labels:
        if terminal == {LABEL_DONE} and not active:
            return None
        return "issue_dependency_terminal_state_conflict"
    if LABEL_BLOCKED in labels:
        return "issue_dependency_blocked"
    if LABEL_RUNNING in labels:
        return "issue_dependency_running"
    if active or not terminal:
        body = str(state.get("body") or "")
        dependencies, parse_reason = parse_runner_dependencies(body)
        if parse_reason is not None:
            return parse_reason
        for nested in dependencies:
            if isinstance(nested, RunnerIssueDependency):
                reason = _issue_dependency_hold_reason(
                    repository,
                    nested,
                    root_issue_number=root_issue_number,
                    seen=seen | {dependency.number},
                )
                if reason is not None:
                    return reason
        return "issue_dependency_unresolved"
    return "issue_dependency_unresolved"


def _pr_dependency_hold_reason(
    repository: str, dependency: RunnerPrDependency
) -> str | None:
    try:
        state = _live_pr_dependency_state(repository, dependency.number)
    except (RuntimeError, json.JSONDecodeError) as exc:
        return str(exc) or "pr_dependency_unresolved"
    if state.get("number") != dependency.number:
        return "pr_dependency_number_mismatch"
    if str(state.get("state") or "").upper() != "MERGED":
        return "pr_dependency_unmerged"
    if not isinstance(state.get("mergedAt"), str) or not state.get("mergedAt"):
        return "pr_dependency_unmerged"
    if state.get("baseRefName") != dependency.base:
        return "pr_dependency_base_mismatch"
    if str(state.get("baseRefOid") or "").lower() != dependency.base_sha:
        return "pr_dependency_base_sha_mismatch"
    if state.get("headRefName") != dependency.head:
        return "pr_dependency_head_mismatch"
    if str(state.get("headRefOid") or "").lower() != dependency.head_sha:
        return "pr_dependency_head_sha_mismatch"
    return None


def runner_dependency_hold_reason(
    issue_number: int,
    task: RunnerTask | None,
    *,
    repository: str | None = None,
) -> str | None:
    if task is None or not task.dependencies:
        return None
    queue_repository = repository or _current_queue_repository()
    for dependency in task.dependencies:
        if isinstance(dependency, RunnerIssueDependency):
            reason = _issue_dependency_hold_reason(
                queue_repository,
                dependency,
                root_issue_number=issue_number,
                seen=frozenset((issue_number,)),
            )
        else:
            reason = _pr_dependency_hold_reason(queue_repository, dependency)
        if reason is not None:
            return reason
    return None


def apply_runner_lane_label(
    issue_number: int, task: RunnerTask | None, repository: str | None = None
) -> None:
    if task is None or not task.has_lane_metadata:
        return

    label = ensure_runner_lane_label(task.lane)
    queue_repository = repository or _current_queue_repository()
    code, output = run_command(
        [
            "gh",
            "issue",
            "edit",
            str(issue_number),
            "--repo",
            queue_repository,
            "--add-label",
            label,
        ]
    )
    if code != 0:
        raise RuntimeError(f"gh issue lane label edit failed:\n{output}")


def ensure_runner_lane_label(lane: RunnerLane, repository: str | None = None) -> str:
    label = RUNNER_LANE_LABELS.get(lane.name)
    if label is None:
        raise ValueError(f"Refusing to create non-allowlisted Runner lane `{lane.name}`.")

    queue_repository = repository or _current_queue_repository()
    code, output = run_command(
        [
            "gh",
            "label",
            "list",
            "--repo",
            queue_repository,
            "--search",
            label,
            "--json",
            "name",
        ]
    )
    if code != 0:
        raise RuntimeError(f"gh runner lane label list failed:\n{output}")

    try:
        existing_labels = json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"gh runner lane label list returned invalid JSON:\n{output}") from exc

    if any(
        isinstance(existing_label, dict) and existing_label.get("name") == label
        for existing_label in existing_labels
    ):
        return label

    code, output = run_command(
        [
            "gh",
            "label",
            "create",
            label,
            "--repo",
            queue_repository,
            "--description",
            RUNNER_LANE_LABEL_DESCRIPTIONS[lane.name],
        ]
    )
    if code != 0:
        raise RuntimeError(f"gh runner lane label create failed:\n{output}")
    return label


def extract_pr_url(report: str) -> str | None:
    match = re.search(r"^Draft PR:\s*(?P<url>\S+)\s*$", report, re.MULTILINE)
    if not match:
        return None
    pr_url = match.group("url")
    if pr_url == "{PR_URL}":
        return None
    return pr_url


def sanitize_public_report(report: str) -> str:
    return re.sub(
        r"(?m)^(?P<label>(?:Draft )?PR):\s*\{PR_URL\}\s*$",
        r"\g<label>: none",
        report,
    )


def runner_memory_config_from_env() -> RunnerMemoryConfig | None:
    db_path = os.environ.get(RUNNER_MEMORY_DB_ENV)
    ledger_path = os.environ.get(RUNNER_MEMORY_LEDGER_ENV)
    if db_path and ledger_path:
        return _pytest_safe_runner_memory_config(
            RunnerMemoryConfig(Path(db_path).expanduser(), Path(ledger_path).expanduser())
        )

    memory_dir = os.environ.get(RUNNER_MEMORY_DIR_ENV)
    if not memory_dir:
        return None

    base = Path(memory_dir).expanduser()
    month = datetime.now(timezone.utc).strftime("%Y_%m")
    return _pytest_safe_runner_memory_config(
        RunnerMemoryConfig(base / "skeleton.db", base / f"events_{month}.jsonl")
    )


def _pytest_safe_runner_memory_config(
    config: RunnerMemoryConfig,
) -> RunnerMemoryConfig | None:
    if "PYTEST_CURRENT_TEST" not in os.environ:
        return config

    tmp_root = Path(tempfile.gettempdir()).resolve(strict=False)
    for path in (config.db_path, config.ledger_path):
        try:
            path.expanduser().resolve(strict=False).relative_to(tmp_root)
        except ValueError:
            return None
    return config


def _public_github_pr_url(report: str) -> str | None:
    pr_url = extract_pr_url(report)
    if pr_url and _PUBLIC_GITHUB_PR_URL_RE.fullmatch(pr_url):
        return pr_url
    return None


def _safe_changed_file(file_name: str) -> str | None:
    normalized = file_name.strip()
    if not normalized:
        return None
    lowered = normalized.lower()
    if (
        normalized.startswith(("/", "~"))
        or "\\" in normalized
        or ".." in Path(normalized).parts
        or lowered.endswith(".env")
        or lowered == ".env"
        or "://" in normalized
        or _SAFE_CHANGED_FILE_RE.fullmatch(normalized) is None
    ):
        return None
    try:
        validate_public_safe_payload({"changed_file": normalized})
    except ValueError:
        return None
    return normalized


def extract_runner_memory_changed_files(report: str) -> list[str]:
    patterns = (
        r"^Changed files:\s*\n(?P<files>(?:- [^\n]+\n?)+)",
        r"^Local worktree changed files:\s*\n(?P<files>(?:- [^\n]+\n?)+)",
    )
    files: list[str] = []
    for pattern in patterns:
        match = re.search(pattern, report or "", re.MULTILINE)
        if match is None:
            continue
        for line in match.group("files").splitlines():
            if not line.startswith("- "):
                continue
            safe_file = _safe_changed_file(line.removeprefix("- "))
            if safe_file is not None and safe_file not in files:
                files.append(safe_file)
    return files


def extract_runner_memory_test_summary(report: str) -> str | None:
    match = re.search(
        r"^Pytest output:\s*\n```(?P<summary>.*?)```",
        report or "",
        re.MULTILINE | re.DOTALL,
    )
    if match is None:
        return None

    summary_lines = []
    for line in match.group("summary").splitlines():
        stripped = line.strip()
        if stripped and _PYTEST_SUMMARY_LINE_RE.search(stripped):
            summary_lines.append(stripped)
        if len(summary_lines) >= 3:
            break
    if not summary_lines:
        return None

    summary = "\n".join(summary_lines)
    try:
        validate_public_safe_payload({"test_summary": summary})
    except ValueError:
        return "redacted unsafe test summary"
    return summary


def _runner_memory_payload(
    *,
    event_type: str,
    issue_number: int,
    project_id: str,
    runner_status: str,
    executor: str | None,
    status: str | None = None,
    report: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "event_type": event_type,
        "issue_number": issue_number,
        "project_id": project_id,
        "runner_status": runner_status,
    }
    if executor in {"codex", "openhands", "maintenance"}:
        payload["executor"] = executor
    if status is not None:
        payload["status"] = status
    if report is not None:
        changed = extract_runner_memory_changed_files(report)
        if changed:
            payload["changed_files"] = changed
        test_summary = extract_runner_memory_test_summary(report)
        if test_summary is not None:
            payload["test_summary"] = test_summary
        pr_url = _public_github_pr_url(report)
        if pr_url is not None:
            payload["pr_url"] = pr_url
    validate_public_safe_payload(payload)
    return payload


def _write_runner_memory_payload(
    payload: dict[str, Any],
    *,
    executor_result: bool,
) -> str | None:
    config = runner_memory_config_from_env()
    if config is None:
        return None
    try:
        memory = SkeletonMemory(config.db_path)
        memory.init_schema()
        if executor_result:
            memory.log_executor_run(payload)
        else:
            memory.log_operator_event(payload)
        AuditLedger(config.ledger_path).append(payload)
    except Exception:
        return RUNNER_MEMORY_WARNING
    return None


SKELETON_MEMORY_RECENT_BACKFILL_EVENTS: tuple[dict[str, Any], ...] = (
    {
        "id": "backfill-skeleton-memory-recent-pr-461",
        "event_type": "skeleton_memory_milestone",
        "project_id": "skeleton",
        "actor": "runner_maintenance",
        "source": "operator_approved_backfill",
        "summary": "PR #461 merged memory stage 1.",
        "pull_request": 461,
        "milestone": "memory_stage_1_merged",
    },
    {
        "id": "backfill-skeleton-memory-recent-pr-465",
        "event_type": "skeleton_memory_milestone",
        "project_id": "skeleton",
        "actor": "runner_maintenance",
        "source": "operator_approved_backfill",
        "summary": "PR #465 merged memory stage 2.",
        "pull_request": 465,
        "milestone": "memory_stage_2_merged",
    },
    {
        "id": "backfill-skeleton-memory-recent-runtime-checkout",
        "event_type": "skeleton_memory_milestone",
        "project_id": "skeleton",
        "actor": "runner_maintenance",
        "source": "operator_approved_backfill",
        "summary": "Runtime checkout synced to 269a0e79d2e5b9df83db96b7d1fa837bad0a5baa.",
        "commit": "269a0e79d2e5b9df83db96b7d1fa837bad0a5baa",
        "milestone": "runtime_checkout_synced",
    },
    {
        "id": "backfill-skeleton-memory-recent-issue-468-smoke",
        "event_type": "skeleton_memory_milestone",
        "project_id": "skeleton",
        "actor": "runner_maintenance",
        "source": "operator_approved_backfill",
        "summary": "Issue #468 confirmed live memory smoke wrote records.",
        "issue_number": 468,
        "milestone": "live_memory_smoke_confirmed",
    },
    {
        "id": "backfill-skeleton-memory-recent-openhands-executor-candidate",
        "event_type": "skeleton_memory_milestone",
        "project_id": "skeleton",
        "actor": "runner_maintenance",
        "source": "operator_approved_backfill",
        "summary": "OpenHands exists on Hetzner as executor candidate, but does not own memory.",
        "executor": "openhands",
        "milestone": "executor_candidate_not_memory_owner",
    },
    {
        "id": "backfill-skeleton-memory-recent-pr-458-hold",
        "event_type": "skeleton_memory_milestone",
        "project_id": "skeleton",
        "actor": "runner_maintenance",
        "source": "operator_approved_backfill",
        "summary": "PR #458 remains hold / do not merge until safety-fix.",
        "pull_request": 458,
        "milestone": "pr_hold_until_safety_fix",
    },
    {
        "id": "backfill-skeleton-memory-recent-memory-boundary",
        "event_type": "skeleton_memory_milestone",
        "project_id": "skeleton",
        "actor": "runner_maintenance",
        "source": "operator_approved_backfill",
        "summary": (
            "Skeleton memory is operational state, not Jeeves memory, not private "
            "document storage, not canon write path."
        ),
        "milestone": "memory_boundary_recorded",
    },
)

SKELETON_MEMORY_RECENT_BACKFILL_PROJECT_STATE: dict[str, Any] = {
    "id": "backfill-skeleton-memory-recent-project-state",
    "project_id": "skeleton",
    "source": "operator_approved_backfill",
    "memory_status": "live_memory_operational",
    "stage_1_pr": 461,
    "stage_2_pr": 465,
    "runtime_checkout_commit": "269a0e79d2e5b9df83db96b7d1fa837bad0a5baa",
    "live_smoke_issue": 468,
    "executor_candidate": "openhands",
    "executor_candidate_owns_memory": False,
    "held_pr": 458,
    "held_pr_reason": "hold_do_not_merge_until_safety_fix",
    "boundaries": [
        "operational_state",
        "not_jeeves_memory",
        "not_private_document_storage",
        "not_canon_write_path",
    ],
    "backfill_policy": "explicit_bounded_public_safe_operator_approved",
    "automatic_canon_promotion": False,
    "decision_records_status": "skipped_no_public_skeleton_memory_writer",
}


def _memory_event_exists(memory: SkeletonMemory, event_id: str) -> bool:
    row = memory.connection.execute(
        "SELECT 1 FROM memory_events WHERE id = ?",
        (event_id,),
    ).fetchone()
    return row is not None


def _append_backfill_ledger_event(
    ledger: AuditLedger, payload: dict[str, Any], event_type: str
) -> None:
    ledger.append(
        {
            **payload,
            "id": f"{payload['id']}-ledger",
            "event_type": event_type,
        }
    )


def backfill_skeleton_memory_recent() -> str:
    task_id = BACKFILL_SKELETON_MEMORY_RECENT
    config = runner_memory_config_from_env()
    if config is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=runner_memory_config_missing"],
            "not_met",
        )

    memory_events_written = 0
    memory_events_existing = 0
    ledger_events_written = 0
    project_state_written = 0
    project_state_existing = 0
    decision_records_written = 0
    decision_records_skipped = 1

    memory = SkeletonMemory(config.db_path)
    memory.init_schema()
    ledger = AuditLedger(config.ledger_path)

    for event in SKELETON_MEMORY_RECENT_BACKFILL_EVENTS:
        validate_public_safe_payload(event)
        event_id = str(event["id"])
        if _memory_event_exists(memory, event_id):
            memory_events_existing += 1
            continue
        memory.log_operator_event(dict(event))
        _append_backfill_ledger_event(ledger, dict(event), "skeleton_memory_backfill_event")
        memory_events_written += 1
        ledger_events_written += 1

    state = dict(SKELETON_MEMORY_RECENT_BACKFILL_PROJECT_STATE)
    validate_public_safe_payload(state)
    if memory.get_project_state("skeleton") == state:
        project_state_existing = 1
    else:
        memory.update_project_state("skeleton", state)
        _append_backfill_ledger_event(
            ledger, state, "skeleton_memory_backfill_project_state"
        )
        project_state_written = 1
        ledger_events_written += 1

    return _maintenance_report(
        "DONE",
        task_id,
        [
            f"memory_events_written={memory_events_written}",
            f"memory_events_existing={memory_events_existing}",
            f"project_state_written={project_state_written}",
            f"project_state_existing={project_state_existing}",
            f"ledger_events_written={ledger_events_written}",
            f"decision_records_written={decision_records_written}",
            f"decision_records_skipped={decision_records_skipped}",
        ],
        "met",
    )


def record_runner_task_picked_up(
    issue_number: int,
    project_id: str,
    executor: str | None,
) -> str | None:
    try:
        payload = _runner_memory_payload(
            event_type="runner_task_picked_up",
            issue_number=issue_number,
            project_id=project_id,
            runner_status="RUNNING",
            executor=executor,
        )
    except Exception:
        return RUNNER_MEMORY_WARNING
    return _write_runner_memory_payload(payload, executor_result=False)


def record_runner_executor_result(
    issue_number: int,
    project_id: str,
    status: str,
    runner_status: str,
    executor: str | None,
    report: str | None,
) -> str | None:
    try:
        payload = _runner_memory_payload(
            event_type="runner_task_executor_result",
            issue_number=issue_number,
            project_id=project_id,
            status=status,
            runner_status=runner_status,
            executor=executor,
            report=report,
        )
    except Exception:
        return RUNNER_MEMORY_WARNING
    return _write_runner_memory_payload(payload, executor_result=True)


def append_memory_warning(report: str, warning: str | None) -> str:
    if not warning:
        return report
    return f"{report.rstrip()}\n\n{warning}"


def extract_pr_number(pr_url: str) -> int | None:
    match = re.search(r"/pulls?/(?P<number>[1-9]\d*)(?:/|$)", pr_url)
    if not match:
        return None
    return int(match.group("number"))


def extract_pr_repository(pr_url: str) -> str | None:
    match = re.fullmatch(
        r"https://github\.com/(?P<owner>[A-Za-z0-9_.-]+)/"
        r"(?P<repo>[A-Za-z0-9_.-]+)/pull/[1-9]\d*/?",
        pr_url,
    )
    if match is None:
        return None
    return f"{match.group('owner')}/{match.group('repo')}"


def _canonical_skeleton_pr_url(pr_number: int) -> str:
    pr_url = f"https://github.com/{QUEUE_REPOSITORY}/pull/{pr_number}"
    if _PUBLIC_GITHUB_PR_URL_RE.fullmatch(pr_url) is None:
        raise RuntimeError("canonical Skeleton PR URL failed validation")
    return pr_url


def extract_runner_report_pr_binding(
    report: str,
) -> tuple[str | None, tuple[str, ...]]:
    commit = re.search(
        r"^Commit:\s*(?P<sha>[0-9a-fA-F]{40})\s*$", report, re.MULTILINE
    )
    files = re.search(
        r"^Changed files:\s*\n(?P<files>(?:- [^\n]+\n?)+)",
        report,
        re.MULTILINE,
    )
    if not commit or not files:
        return None, ()

    changed_files = tuple(
        line.removeprefix("- ").strip()
        for line in files.group("files").splitlines()
        if line.startswith("- ") and line.removeprefix("- ").strip()
    )
    if not changed_files:
        return None, ()
    return commit.group("sha"), changed_files


def build_telegram_message(
    issue_number: int,
    status: str,
    report: str | None = None,
    target_repository: str | None = None,
) -> str:
    if target_repository is None:
        lines = [
            f"Проєкт: {_telegram_project_name(REPO)}",
            f"Задача: #{issue_number}",
            f"Статус: {status}",
        ]
    else:
        lines = [
            f"Проєкт: {_telegram_project_name(target_repository)}",
            f"Репозиторій: {target_repository}",
            f"Задача: #{issue_number}",
            f"Статус: {status}",
        ]
    if report and target_repository is not None:
        pr_url = extract_pr_url(report)
        if pr_url:
            lines.append(f"PR: {pr_url}")
    return "\n".join(lines)


TELEGRAM_CALLBACK_REPO_KEYS = {
    "alanua/Skeleton": "s",
    "alanua/bauclock": "b",
    "alanua/Lavalamp": "l",
    "alanua/LumenFlow": "f",
}
_NOTIFICATION_ISSUE_CACHE: dict[tuple[str, int, str], dict[str, Any]] = {}


def _telegram_callback_data(button: dict[str, Any]) -> str:
    callback_payload = button.get("callback_payload")
    payload = callback_payload if isinstance(callback_payload, dict) else {}
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    action = re.sub(r"[^a-z_]", "", str(button.get("action") or ""))[:12]
    pr_number = payload.get("pr_number") if isinstance(payload.get("pr_number"), int) else 0
    repo = str(payload.get("repo") or REPO)
    head_sha = str(payload.get("head_sha") or "").lower()
    head_marker = head_sha[:8] if re.fullmatch(r"[0-9a-f]{40}", head_sha) else "nosha"
    hmac_secret = os.environ.get(TELEGRAM_CALLBACK_HMAC_ENV)
    repo_key = TELEGRAM_CALLBACK_REPO_KEYS.get(repo)
    if repo != REPO and repo_key is None:
        raise ValueError("Telegram callback repo is not allowlisted.")
    callback_prefix = (
        f"tpr2:{action}:{repo_key}:p{pr_number}:{head_marker}"
        if repo != REPO
        else f"tpr1:{action}:p{pr_number}:{head_marker}"
    )
    digest = (
        hmac.new(
            hmac_secret.encode("utf-8"),
            callback_prefix.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()[:12]
        if hmac_secret
        else hashlib.sha256(encoded).hexdigest()[:12]
    )
    callback_data = f"{callback_prefix}:{digest}"
    if len(callback_data.encode("utf-8")) > TELEGRAM_CALLBACK_DATA_LIMIT:
        raise ValueError("Telegram callback_data exceeded its bound.")
    return callback_data


def card_payload_to_inline_keyboard(card_payload: dict[str, Any]) -> dict[str, Any]:
    inline_keyboard = []
    for button in card_payload.get("buttons", []):
        if not isinstance(button, dict) or not isinstance(button.get("label"), str):
            continue

        telegram_button = {"text": button["label"]}
        if isinstance(button.get("url"), str):
            telegram_button["url"] = button["url"]
        else:
            telegram_button["callback_data"] = _telegram_callback_data(button)
        inline_keyboard.append([telegram_button])
    return {"inline_keyboard": inline_keyboard}


def _telegram_project_name(target_repository: str) -> str:
    project_name = target_repository.rsplit("/", 1)[-1].strip()
    return project_name or target_repository


def _build_pr_ready_operator_text(
    pr_number: int,
    target_repository: str = REPO,
    *,
    source_issue_number: int | None = None,
    include_approval_instruction: bool = True,
) -> str:
    del pr_number
    status = "очікує схвалення" if include_approval_instruction else "готово до перегляду"
    comment = (
        "Перевір у ChatGPT перед схваленням."
        if include_approval_instruction
        else "Відкрий PR, якщо потрібні деталі."
    )
    if target_repository == REPO:
        lines = [
            f"Проєкт: {_telegram_project_name(target_repository)}",
        ]
        if source_issue_number is not None:
            lines.append(f"Задача: #{source_issue_number}")
        lines.extend((f"Статус: {status}", f"Коментар: {comment}"))
    else:
        lines = [
            f"Проєкт: {_telegram_project_name(target_repository)}",
            f"Репозиторій: {target_repository}",
        ]
        if source_issue_number is not None:
            lines.append(f"Задача: #{source_issue_number}")
        lines.extend((f"Статус: {status}", f"Коментар: {comment}"))
    return "\n".join(lines)


def _localize_pr_ready_card_payload(
    card_payload: dict[str, Any],
    pr_number: int,
    target_repository: str = REPO,
    source_issue_number: int | None = None,
) -> dict[str, Any]:
    buttons = []
    for button in card_payload.get("buttons", []):
        if not isinstance(button, dict):
            continue
        action = str(button.get("action") or "")
        buttons.append(
            {
                **button,
                "label": TELEGRAM_PR_READY_BUTTON_LABELS.get(
                    action, str(button.get("label") or "")
                ),
            }
        )
    return {
        **card_payload,
        "text": _build_pr_ready_operator_text(
            pr_number,
            target_repository,
            source_issue_number=source_issue_number,
            include_approval_instruction=True,
        ),
        "buttons": buttons,
    }


def _build_details_only_card_payload(
    pr_url: str,
    pr_number: int,
    target_repository: str = REPO,
    source_issue_number: int | None = None,
) -> dict[str, Any]:
    callback_base = {"repo": target_repository, "pr_number": pr_number, "pr_url": pr_url}
    return {
        "text": _build_pr_ready_operator_text(
            pr_number,
            target_repository,
            source_issue_number=source_issue_number,
            include_approval_instruction=False,
        ),
        "buttons": [
            {
                "action": "details",
                "label": TELEGRAM_PR_READY_BUTTON_LABELS["details"],
                "callback_payload": {**callback_base, "action": "details"},
            },
            {
                "action": "open_pr",
                "label": TELEGRAM_PR_READY_BUTTON_LABELS["open_pr"],
                "callback_payload": {**callback_base, "action": "open_pr"},
                "url": pr_url,
            },
        ],
    }


def build_done_pr_ready_card_payload(
    report: str,
    target_repository: str = REPO,
    source_issue_number: int | None = None,
) -> dict[str, Any] | None:
    pr_url = extract_pr_url(report)
    if not pr_url:
        return None

    pr_number = extract_pr_number(pr_url)
    if pr_number is None:
        return None

    head_sha, changed_files = extract_runner_report_pr_binding(report)
    if head_sha is None or not changed_files:
        return _build_details_only_card_payload(
            pr_url, pr_number, target_repository, source_issue_number
        )

    if target_repository != REPO:
        return _build_details_only_card_payload(
            pr_url, pr_number, target_repository, source_issue_number
        )

    try:
        # Runner reports the commit pushed immediately before its draft PR URL;
        # that commit is the reviewed head for this DONE notification.
        return _localize_pr_ready_card_payload(
            build_pr_ready_card_payload(
                repo=REPO,
                pr_number=pr_number,
                head_sha=head_sha,
                changed_files=changed_files,
                test_summary=TELEGRAM_CARD_TEST_SUMMARY,
                risk_summary=TELEGRAM_CARD_RISK_SUMMARY,
                pr_url=pr_url,
            ),
            pr_number,
            target_repository,
            source_issue_number,
        )
    except ValueError:
        return _build_details_only_card_payload(
            pr_url, pr_number, target_repository, source_issue_number
        )


def send_telegram_notification(
    message: str, reply_markup: dict[str, Any] | None = None
) -> None:
    bot_token = os.environ.get("SKELETON_TG_BOT")
    chat_id = os.environ.get("SKELETON_TG_CHAT")
    if not bot_token or not chat_id:
        return

    request_fields = {
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": "true",
    }
    if reply_markup is not None:
        request_fields["reply_markup"] = json.dumps(
            reply_markup,
            sort_keys=True,
            separators=(",", ":"),
        )
    payload = urllib.parse.urlencode(request_fields).encode("utf-8")
    request = urllib.request.Request(
        f"{TELEGRAM_API_BASE}/bot{bot_token}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=TELEGRAM_TIMEOUT_SECONDS):
        pass


def get_notification_issue(
    issue_number: int, repository: str | None = None
) -> dict[str, Any]:
    queue_repository = repository or _current_queue_repository()
    code, output = run_command(
        [
            "gh",
            "issue",
            "view",
            str(issue_number),
            "--repo",
            queue_repository,
            "--json",
            "number,body,state,url,closed,labels",
        ]
    )
    if code != 0:
        raise RuntimeError(f"gh issue view failed:\n{output}")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("gh issue view returned non-object JSON")
    return parsed


def notification_task_issue(
    issue_number: int, status: str, repository: str | None = None
) -> dict[str, Any] | None:
    expected_label = FINAL_LABELS_BY_STATUS.get(status)
    if expected_label is None:
        return None

    queue_repository = repository or _current_queue_repository()
    issue = get_notification_issue(issue_number, queue_repository)
    if not is_open_task_issue(issue):
        return None
    if not has_runner_task_body(issue.get("body") or ""):
        return None
    if expected_label not in label_names(issue.get("labels")):
        return None
    _NOTIFICATION_ISSUE_CACHE[(queue_repository, issue_number, status)] = issue
    return issue


def should_notify_task_finished(
    issue_number: int, status: str, repository: str | None = None
) -> bool:
    return notification_task_issue(issue_number, status, repository) is not None


def notification_target_repository(issue: dict[str, Any]) -> str:
    try:
        _target_project, target_repository, reason = resolve_target_project_metadata(
            str(issue.get("body") or ""),
            default_repository=_current_queue_repository(),
        )
        if reason is None and target_repository in ALLOWED_TARGET_REPOSITORIES:
            return target_repository
    except Exception:
        pass
    return QUEUE_REPOSITORY


def notify_task_finished(
    issue_number: int,
    status: str,
    report: str | None = None,
    repository: str | None = None,
) -> None:
    try:
        queue_repository = repository or _current_queue_repository()
        if not should_notify_task_finished(issue_number, status, queue_repository):
            return
        issue = _NOTIFICATION_ISSUE_CACHE.pop(
            (queue_repository, issue_number, status), None
        )
        target_repository = (
            notification_target_repository(issue)
            if issue is not None
            else queue_repository
        )
        plain_target_repository = (
            target_repository if target_repository != REPO else None
        )
        plain_message = build_telegram_message(
            issue_number, status, report, plain_target_repository
        )
        if status != "DONE" or not report:
            send_telegram_notification(plain_message)
            return

        try:
            card_payload = build_done_pr_ready_card_payload(
                report,
                target_repository,
                source_issue_number=issue_number,
            )
        except Exception:
            send_telegram_notification(plain_message)
            return

        if card_payload is None:
            send_telegram_notification(plain_message)
            return

        try:
            send_telegram_notification(
                str(card_payload["text"]),
                card_payload_to_inline_keyboard(card_payload),
            )
        except Exception:
            send_telegram_notification(plain_message)
    except Exception:
        return


def ensure_clean_worktree(workdir: str) -> tuple[bool, str]:
    cleanup_runtime_artifacts(workdir)
    code, output = run_command(["git", "status", "--short"], cwd=workdir)
    if code != 0:
        return False, output
    return output.strip() == "", output


def changed_files(workdir: str) -> list[str]:
    cleanup_runtime_artifacts(workdir)
    files: set[str] = set()
    for command in (
        ["git", "diff", "--name-only"],
        ["git", "diff", "--cached", "--name-only"],
        ["git", "ls-files", "--others", "--exclude-standard"],
    ):
        code, output = run_command(command, cwd=workdir)
        if code != 0:
            raise RuntimeError(f"{' '.join(command)} failed:\n{output}")
        files.update(line.strip() for line in output.splitlines() if line.strip())
    return sorted(files)


def finalize_success(issue: dict[str, Any], workdir: str, codex_output: str) -> str:
    issue_number = int(issue["number"])
    files = changed_files(workdir)
    if not files:
        cleanup_runtime_artifacts(workdir)
        return (
            "DONE: Codex completed successfully with no file changes.\n\n"
            "Runtime artifacts cleaned after Codex execution.\n\n"
            f"Codex output:\n```\n{codex_output.strip()}\n```"
        )

    checks: list[tuple[str, str]] = []

    for command in (
        ["git", "diff", "--check"],
        ["python3", "-m", "pytest", "-q"],
    ):
        code, output = _run_finalization_validation_command(command, cwd=workdir)
        checks.append((" ".join(command), output))
        if code != 0:
            raise RuntimeError(f"{' '.join(command)} failed:\n{output}")

    cleanup_runtime_artifacts(workdir)
    files = changed_files(workdir)

    for command in (
        ["git", "add", *files],
        ["git", "diff", "--cached", "--check"],
        ["git", "commit", "-m", f"runner: issue #{issue_number} task"],
        [
            "git",
            "push",
            "--force-with-lease",
            "-u",
            "origin",
            issue_branch(issue_number),
        ],
    ):
        code, output = run_command(command, cwd=workdir)
        checks.append((" ".join(command), output))
        if code != 0:
            raise RuntimeError(f"{' '.join(command)} failed:\n{output}")

    cleanup_runtime_artifacts(workdir)

    code, commit_sha = run_command(["git", "rev-parse", "HEAD"], cwd=workdir)
    if code != 0:
        raise RuntimeError(f"git rev-parse HEAD failed:\n{commit_sha}")
    commit_sha = commit_sha.strip()

    pr_title = f"Runner task #{issue_number}: {issue.get('title', '').strip()}"
    pr_body = f"Automated Runner task from issue #{issue_number}."
    pr_command = [
        "gh",
        "pr",
        "create",
        "--repo",
        REPO,
        "--base",
        "main",
        "--head",
        issue_branch(issue_number),
        "--title",
        pr_title,
        "--body",
        pr_body,
        "--draft",
    ]
    pr_code, pr_output = run_command(pr_command, cwd=workdir)
    if pr_code == 0:
        pr_url = pr_output.strip()
    else:
        view_code, view_output = run_command(
            [
                "gh",
                "pr",
                "view",
                issue_branch(issue_number),
                "--repo",
                REPO,
                "--json",
                "url",
                "--jq",
                ".url",
            ],
            cwd=workdir,
        )
        if view_code != 0:
            raise RuntimeError(
                f"gh pr create failed:\n{pr_output}\n\ngh pr view failed:\n{view_output}"
            )
        pr_url = view_output.strip()

    pytest_output = next(
        output for command, output in checks if command == "python3 -m pytest -q"
    )
    return (
        "DONE: Codex completed successfully and produced file changes.\n\n"
        "Changed files:\n"
        + "\n".join(f"- {file_name}" for file_name in files)
        + "\n\n"
        f"Pytest output:\n```\n{pytest_output.strip()}\n```\n\n"
        f"Commit: {commit_sha}\n"
        f"Draft PR: {pr_url}"
    )


def _inferred_single_task_allowed_file(body: str) -> frozenset[str]:
    task_fields = _shadow_task_block_mapping(body)
    value = task_fields.get("allowed_files")
    if (
        not isinstance(value, list)
        or len(value) != 1
        or not isinstance(value[0], str)
        or not _safe_issue_publish_file_path(value[0])
    ):
        return frozenset()
    return frozenset((value[0],))


def _codegen_publish_allowed_files(body: str) -> tuple[frozenset[str], str | None]:
    allowed_files, reason = _issue_publish_allowed_files(_metadata_before_task(body))
    if reason != "missing_allowed_files":
        return allowed_files, reason
    inferred = _inferred_single_task_allowed_file(body)
    if inferred:
        return inferred, None
    return allowed_files, reason


def _codegen_existing_pr_publish_preflight(
    request: CodegenExistingPrWorktreeRequest,
) -> tuple[str | None, dict[str, Any] | None, str | None]:
    try:
        pr_state, _metadata_source = _get_pr_branch_validation_state(
            REPO, request.pr_number
        )
    except RuntimeError:
        return None, None, "pr_metadata_unavailable"
    if pr_state.get("number") != request.pr_number:
        return None, pr_state, "pr_number_mismatch"
    if pr_state.get("state") != "OPEN":
        return None, pr_state, "pr_not_open"
    head_sha = str(pr_state.get("headRefOid") or "").lower()
    if head_sha != request.expected_head_sha:
        return None, pr_state, "pr_head_sha_mismatch"
    head_branch = str(pr_state.get("headRefName") or "")
    if (
        request.expected_head_branch is not None
        and head_branch != request.expected_head_branch
    ):
        return None, pr_state, "pr_head_branch_mismatch"
    if not _safe_target_base_branch_name(head_branch):
        return None, pr_state, "pr_head_branch_unsafe"
    return head_branch, pr_state, None


def _codegen_existing_pr_publish_post_push_preflight(
    request: CodegenExistingPrWorktreeRequest,
    *,
    expected_head_branch: str,
    pushed_head_sha: str,
) -> tuple[str | None, dict[str, Any] | None, str | None, int]:
    post_push_request = CodegenExistingPrWorktreeRequest(
        pr_number=request.pr_number,
        expected_head_sha=pushed_head_sha,
        expected_head_branch=expected_head_branch,
    )
    for attempt in range(1, POST_PUSH_PR_HEAD_PROPAGATION_MAX_ATTEMPTS + 1):
        head_branch, pr_state, reason = _codegen_existing_pr_publish_preflight(
            post_push_request
        )
        if reason is None and head_branch == expected_head_branch:
            return head_branch, pr_state, None, attempt
        if reason != "pr_head_sha_mismatch":
            return head_branch, pr_state, reason or "pr_head_branch_mismatch", attempt
        if attempt < POST_PUSH_PR_HEAD_PROPAGATION_MAX_ATTEMPTS:
            time.sleep(POST_PUSH_PR_HEAD_PROPAGATION_BACKOFF_SECONDS)
    return (
        None,
        pr_state,
        "pr_head_sha_mismatch",
        POST_PUSH_PR_HEAD_PROPAGATION_MAX_ATTEMPTS,
    )


def finalize_existing_pr_success(
    issue: dict[str, Any],
    workdir: str,
    codex_output: str,
    issue_body: str,
    request: CodegenExistingPrWorktreeRequest,
) -> str:
    issue_number = int(issue["number"])
    allowed_files, allowed_reason = _codegen_publish_allowed_files(issue_body)
    if allowed_reason is not None:
        raise RuntimeError(
            "Existing PR update requires exact safe allowed files: "
            f"{allowed_reason}"
        )

    head_branch, _pr_state, preflight_reason = _codegen_existing_pr_publish_preflight(
        request
    )
    if preflight_reason is not None or head_branch is None:
        raise RuntimeError(
            "Existing PR update preflight failed before mutation: "
            f"{preflight_reason or 'pr_head_branch_unavailable'}"
        )

    files = changed_files(workdir)
    if not files:
        cleanup_runtime_artifacts(workdir)
        return (
            "DONE: Codex completed successfully with no file changes.\n\n"
            "Runtime artifacts cleaned after Codex execution.\n\n"
            f"Codex output:\n```\n{codex_output.strip()}\n```"
        )
    if not set(files) <= allowed_files:
        raise RuntimeError("Existing PR update changed files outside allowed_files.")

    checks: list[tuple[str, str]] = []
    for command in (
        ["git", "diff", "--check"],
        ["python3", "-m", "pytest", "-q"],
    ):
        code, output = _run_finalization_validation_command(command, cwd=workdir)
        checks.append((" ".join(command), output))
        if code != 0:
            raise RuntimeError(f"{' '.join(command)} failed:\n{output}")

    cleanup_runtime_artifacts(workdir)
    files = changed_files(workdir)
    if not files:
        return (
            "DONE: Codex completed successfully with no file changes.\n\n"
            "Runtime artifacts cleaned after Codex execution.\n\n"
            f"Codex output:\n```\n{codex_output.strip()}\n```"
        )
    if not set(files) <= allowed_files:
        raise RuntimeError("Existing PR update changed files outside allowed_files.")

    for command in (
        ["git", "add", "--", *files],
        ["git", "diff", "--cached", "--check"],
        ["git", "commit", "-m", f"runner: issue #{issue_number} update existing PR"],
    ):
        code, output = run_command(command, cwd=workdir)
        checks.append((" ".join(command), output))
        if code != 0:
            raise RuntimeError(f"{' '.join(command)} failed:\n{output}")

    cleanup_runtime_artifacts(workdir)
    code, commit_sha = run_command(["git", "rev-parse", "HEAD"], cwd=workdir)
    if code != 0:
        raise RuntimeError(f"git rev-parse HEAD failed:\n{commit_sha}")
    commit_sha = commit_sha.strip().lower()
    if (
        _HEAD_SHA_RE.fullmatch(commit_sha) is None
        or commit_sha == request.expected_head_sha
    ):
        raise RuntimeError("Existing PR update produced invalid or unchanged head SHA.")

    code, output = run_command(
        [
            "git",
            "push",
            "origin",
            f"--force-with-lease={head_branch}:{request.expected_head_sha}",
            f"HEAD:refs/heads/{head_branch}",
        ],
        cwd=workdir,
    )
    checks.append(("git push existing PR head", output))
    if code != 0:
        raise RuntimeError(f"git push existing PR head failed:\n{output}")

    (
        refreshed_head_branch,
        post_state,
        post_reason,
        post_push_attempts,
    ) = _codegen_existing_pr_publish_post_push_preflight(
        request,
        expected_head_branch=head_branch,
        pushed_head_sha=commit_sha,
    )
    if post_reason is not None or refreshed_head_branch != head_branch:
        raise RuntimeError(
            "Existing PR update post-push verification failed: "
            f"{post_reason or 'pr_head_branch_mismatch'}"
        )
    pr_url = _canonical_skeleton_pr_url(request.pr_number)
    reported_pr_url = _existing_pr_publish_pr_url(post_state or {})
    if reported_pr_url is not None and reported_pr_url.rstrip("/") != pr_url:
        raise RuntimeError("Existing PR update post-push PR URL mismatch.")

    pytest_output = next(
        output for command, output in checks if command == "python3 -m pytest -q"
    )
    return (
        "DONE: Codex completed successfully and updated the existing PR.\n\n"
        "Changed files:\n"
        + "\n".join(f"- {file_name}" for file_name in files)
        + "\n\n"
        f"Pytest output:\n```\n{pytest_output.strip()}\n```\n\n"
        f"Commit: {commit_sha}\n"
        f"Existing PR: {pr_url}\n"
        f"existing_pr_url={pr_url}\n"
        f"existing_pr={request.pr_number}\n"
        f"existing_pr_head_branch={head_branch}\n"
        f"post_push_pr_metadata_attempts={post_push_attempts}\n"
        f"replacement_pr_created=false"
    )


def finalize_local_worktree_success(
    workdir: str, codex_output: str, runner_task: RunnerTask
) -> str:
    files = changed_files(workdir)
    cleanup_runtime_artifacts(workdir)
    file_summary = (
        "Local worktree changed files:\n"
        + "\n".join(f"- {file_name}" for file_name in files)
        if files
        else "Local worktree changed files: none"
    )
    diff_summary = local_worktree_recovery_diff(workdir)
    return (
        f"{_LOCAL_WORKTREE_DONE_PREFIX}\n\n"
        f"{_LOCAL_WORKTREE_BOUNDED_FINALIZATION_EVIDENCE}\n"
        f"Selected Project: {runner_task.target_project}\n"
        f"Selected Repository: {runner_task.target_repository}\n"
        f"Issue worktree: `{workdir}`\n"
        "Target-repo output: not created.\n\n"
        f"{file_summary}\n\n"
        f"{diff_summary}\n\n"
        f"Codex output:\n```\n{codex_output.strip()}\n```"
    )


def _codegen_explicit_no_code_gap_proven(issue_body: str, codex_output: str) -> bool:
    expected_output = _expected_output_value(issue_body)
    if isinstance(expected_output, str):
        expected_output_items = tuple(
            item.strip() for item in re.split(r"[\n,;]+", expected_output)
        )
    elif isinstance(expected_output, list) and all(
        isinstance(item, str) for item in expected_output
    ):
        expected_output_items = tuple(item.strip() for item in expected_output)
    else:
        expected_output_items = ()
    no_code_gap_allowed = "NO_CODE_GAP_ALLOWED" in expected_output_items
    final_answer = final_codex_answer(codex_output)
    return (
        no_code_gap_allowed
        and _body_field(final_answer, "NO_CODE_GAP Proof") == "true"
        and _first_final_status(final_answer) == "DONE"
    )


def _target_project_publication_body(
    *,
    issue_number: int,
    issue_body: str,
    runner_task: RunnerTask,
    source_repository: str,
    issue_workdir: str | Path | None = None,
) -> str:
    allowed_files, allowed_reason = _codegen_publish_allowed_files(issue_body)
    if allowed_reason is not None:
        raise RuntimeError(f"publication_contract_{allowed_reason}")
    base_branch = runner_task.base or "main"
    recovery_metadata: list[str] = []
    if issue_workdir is not None:
        canonical_path = target_repository_issue_worktree_path(
            runner_task.target_repository,
            issue_number,
            source_repository,
        )
        actual_path = Path(issue_workdir).expanduser()
        if runner_task.base_sha is None:
            if actual_path.name != canonical_path.name:
                raise RuntimeError("publication_contract_recovery_base_sha_missing")
        else:
            expected_recovery_path = _bounded_wrong_base_recovery_path(
                canonical_path,
                runner_task.base_sha,
            )
            if actual_path.name != canonical_path.name:
                if actual_path.name != expected_recovery_path.name:
                    raise RuntimeError("publication_contract_recovery_worktree_mismatch")
                recovery_metadata.append(
                    f"Recovery Worktree: {expected_recovery_path.name}"
                )
    metadata = [
        f"Target Project: {runner_task.target_project}",
        f"Target Repository: {runner_task.target_repository}",
        f"Source Repository: {source_repository}",
        f"Source Issue: {issue_number}",
        f"Base Branch: {base_branch}",
        *([f"Base SHA: {runner_task.base_sha}"] if runner_task.base_sha is not None else []),
        *recovery_metadata,
        f"Output Branch: {issue_branch(issue_number, source_repository)}",
        "Draft PR: true",
        *_target_project_publication_existing_pr_metadata(issue_body),
        "Allowed Files:",
        *(f"- {path}" for path in sorted(allowed_files)),
    ]
    return "\n".join(
        (
            *metadata,
            "",
            "```task",
            "Publish the target-project issue worktree through the registered Runner route.",
            "```",
        )
    )


def _target_project_publication_existing_pr_metadata(issue_body: str) -> list[str]:
    declared_pr = _declared_existing_pr_number(issue_body)
    if declared_pr is None:
        return []
    expected_head_sha = _declared_existing_pr_expected_head_sha(issue_body)
    if expected_head_sha is None:
        raise RuntimeError("publication_contract_existing_pr_head_sha_missing")
    expected_head_branch = _declared_existing_pr_expected_head_branch(issue_body)
    if expected_head_branch is None:
        raise RuntimeError("publication_contract_existing_pr_head_branch_missing")
    return [
        f"Existing PR: {declared_pr}",
        f"Expected PR Head SHA: {expected_head_sha}",
        f"Expected PR Head Branch: {expected_head_branch}",
    ]


def _codegen_requires_target_publication(issue_body: str) -> bool:
    expected_output = _expected_output_value(issue_body)
    if isinstance(expected_output, list):
        expected_text = " ".join(str(item) for item in expected_output)
    else:
        expected_text = str(expected_output or "")
    haystack = expected_text.lower()
    durable_terms = (
        "draft pr",
        "pull request",
        " pr ",
        "durable output",
        "durable target output",
        "repository edits",
        "repo edits",
        "changed allowlisted target files",
    )
    return any(term in f" {haystack} " for term in durable_terms)


def publish_local_target_worktree_result(
    *,
    issue_number: int,
    issue_body: str,
    issue_workdir: str,
    codex_output: str,
    runner_task: RunnerTask,
    source_repository: str,
) -> tuple[str, bool]:
    files = changed_files(issue_workdir)
    if not files:
        if _codegen_explicit_no_code_gap_proven(issue_body, codex_output):
            return finalize_local_worktree_success(issue_workdir, codex_output, runner_task), True
        return (
            "BLOCKED: Runner detected NO_PROGRESS for a cross-project codegen task.\n\n"
            "reason=NO_PROGRESS_ZERO_TARGET_CHANGES\n"
            f"source_repository={source_repository}\n"
            f"source_issue={issue_number}\n"
            f"target_repository={runner_task.target_repository}\n"
            "target_publication=not_started\n"
            "issue_state=publication_not_terminal\n"
            + issue_workspace_review_note(issue_workdir)
            + f"\n\nCodex output:\n```\n{codex_output.strip()}\n```",
            False,
        )

    local_report = finalize_local_worktree_success(issue_workdir, codex_output, runner_task)
    try:
        publish_body = _target_project_publication_body(
            issue_number=issue_number,
            issue_body=issue_body,
            runner_task=runner_task,
            source_repository=source_repository,
            issue_workdir=issue_workdir,
        )
    except RuntimeError as exc:
        return (
            "BLOCKED: Target-project publication continuation could not be registered.\n\n"
            f"reason={str(exc) or 'publication_contract_failure'}\n"
            f"source_repository={source_repository}\n"
            f"source_issue={issue_number}\n"
            f"target_repository={runner_task.target_repository}\n"
            "target_publication=not_started\n"
            "issue_state=publication_not_terminal\n\n"
            f"{local_report}"
            + issue_workspace_review_note(issue_workdir),
            False,
        )

    publish_report = publish_target_project_issue_worktree_pr(publish_body)
    if maintenance_report_status(publish_report) != "DONE":
        return (
            "BLOCKED: Target-project publication is pending or failed.\n\n"
            f"source_repository={source_repository}\n"
            f"source_issue={issue_number}\n"
            f"target_repository={runner_task.target_repository}\n"
            "target_publication=not_done\n"
            "issue_state=publication_not_terminal\n\n"
            "Target publication report:\n"
            f"```\n{publish_report.strip()}\n```\n\n"
            f"{local_report}"
            + issue_workspace_review_note(issue_workdir),
            False,
        )

    return (
        f"{local_report.rstrip()}\n\n"
        "Target publication report:\n"
        f"```\n{publish_report.strip()}\n```\n"
        "target_publication=done",
        True,
    )


def local_worktree_recovery_diff(workdir: str) -> str:
    code, output = run_command(
        ["git", "diff", "--no-ext-diff", "--binary", "HEAD", "--"], cwd=workdir
    )
    if code != 0:
        return "Local worktree git diff: unavailable (git diff failed)."

    diff = output.strip()
    if not diff:
        return "Local worktree git diff: none"

    try:
        validate_public_safe_payload({"recovery_patch": diff})
    except ValueError:
        return (
            "Local worktree git diff: omitted because the patch is not bounded "
            "public-safe issue-comment content."
        )

    return f"Local worktree git diff:\n```diff\n{diff}\n```"


def block_issue(
    issue_number: int,
    message: str,
    remove_label: str = LABEL_READY,
    runner_task: RunnerTask | None = None,
    result_status: str = "BLOCKED",
    retry_decision: RetryDecision | None = None,
) -> None:
    report = report_runner_lane(f"BLOCKED: {message}", runner_task)
    if retry_decision is not None:
        report = append_retry_fields(report, retry_decision)
    warning = record_runner_executor_result(
        issue_number,
        runner_task.target_project if runner_task is not None else "skeleton",
        result_status,
        "BLOCKED",
        "codex" if runner_task is not None else None,
        report,
    )
    post_issue_comment(issue_number, append_memory_warning(report, warning))
    set_issue_label(issue_number, remove_label, LABEL_BLOCKED)
    notify_task_finished(issue_number, "BLOCKED")
    maybe_replenish_runner_queue_after_completion()


def _maintenance_report(
    status: str, task_id: str, status_lines: list[str], success_criteria: str
) -> str:
    if status == "DONE":
        heading = "DONE: Runner host maintenance task completed."
    elif status == "NEEDS_OPERATOR" or task_id == PUBLISH_EXISTING_ISSUE_WORKTREE:
        heading = "NEEDS_OPERATOR: Runner host maintenance task needs operator action."
    else:
        heading = "BLOCKED: Runner host maintenance task did not complete."
    return "\n".join(
        (
            heading,
            f"maintenance_task_id={task_id}",
            *_sanitize_maintenance_status_lines(status_lines),
            f"success_criteria={success_criteria}",
        )
    )


def _loop_state_db_path() -> tuple[Path | None, str | None]:
    return _executor_loop_state_db_path(
        environment=os.environ,
        env_var_name=LOOP_STATE_DB_ENV,
        root=ROOT,
        path_has_symlink_component=_path_has_symlink_component,
        path_is_relative_to=lambda path, parent: (
            _path_is_inside_public_repo_boundary(path)
            if parent.resolve(strict=False) == ROOT.resolve(strict=False)
            else _path_is_relative_to(path, parent)
        ),
    )


def _loop_task_packet_from_body(body: str) -> object:
    return _executor_loop_task_packet_from_body(
        body,
        extract_task_block=extract_task_block,
    )


def _loop_receipt_status_line(key: str, value: object) -> str:
    return _executor_loop_receipt_status_line(key, value)


def _loop_receipt_report(receipt: object) -> str:
    return _executor_loop_receipt_report(
        receipt,
        task_id=LOOP_ENGINE_PACKET,
        maintenance_report=_maintenance_report,
    )


def loop_engine_packet(body: str) -> str:
    return _execute_loop_engine_packet(
        body,
        task_id=LOOP_ENGINE_PACKET,
        state_db_path=_loop_state_db_path,
        task_packet_from_body=_loop_task_packet_from_body,
        receipt_report=_loop_receipt_report,
        maintenance_report=_maintenance_report,
        store_factory=LoopStateStore,
        engine_factory=LoopEngine,
        policy_factory=LoopPolicy,
        packet_runner=run_loop_task_packet,
    )


def _sanitize_maintenance_status_lines(status_lines: list[str]) -> list[str]:
    sanitized: list[str] = []
    for line in status_lines:
        safe_line = _sanitize_maintenance_status_line(line)
        if safe_line is not None:
            sanitized.append(safe_line)
    return sanitized


def _maintenance_status_value_is_safe(key: str, value: str) -> bool:
    if (
        not value
        or "=" in value
        or _MAINTENANCE_SENSITIVE_VALUE_RE.search(value)
        or value.startswith(("/", "~"))
        or "\\" in value
        or ".." in value
    ):
        return False
    if key in _MAINTENANCE_PR_URL_KEYS:
        return _PUBLIC_GITHUB_PR_URL_RE.fullmatch(value) is not None
    if "://" in value:
        return False
    return _MAINTENANCE_SYMBOLIC_VALUE_RE.fullmatch(value) is not None


def _sanitize_maintenance_status_line(line: str) -> str | None:
    if "\n" in line or "\r" in line:
        return None
    tokens = line.strip().split()
    if not tokens:
        return None
    normalized: list[str] = []
    for token in tokens:
        if token.count("=") != 1:
            return None
        key, value = token.split("=", 1)
        if (
            _MAINTENANCE_ASSIGNMENT_KEY_RE.fullmatch(key) is None
            or key not in _MAINTENANCE_PUBLIC_STATUS_KEYS
            or key in _MAINTENANCE_FORBIDDEN_STATUS_KEYS
            or not _maintenance_status_value_is_safe(key, value)
        ):
            return None
        normalized.append(f"{key}={value}")
    return " ".join(normalized)


def _verified_public_certificate_report_block(report: str) -> bool:
    match = re.search(
        r"(?ms)^public_certificate_pem_start\n(?P<cert>-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----)\npublic_certificate_pem_end$",
        report or "",
    )
    if match is None:
        return False
    cert = match.group("cert")
    return not any(marker in cert for marker in PRIVATE_KEY_MARKERS)


def _verified_encrypted_result_report_block(report: str) -> bool:
    match = re.search(
        r"(?ms)^encrypted_result_cms_b64_start\n(?P<payload>[A-Za-z0-9+/=\r\n]+)\nencrypted_result_cms_b64_end$",
        report or "",
    )
    if match is None:
        return False
    compact = "".join(match.group("payload").split())
    if len(compact) < 16 or len(compact) > 4 * 1024 * 1024:
        return False
    try:
        decoded = base64.b64decode(compact.encode("ascii"), validate=True)
    except (binascii.Error, ValueError):
        return False
    return len(decoded) > 0


_HOST_INVENTORY_VALUE_RE = re.compile(r"[^A-Za-z0-9._:+-]+")


def _sanitized_host_inventory_value(value: object, *, fallback: str = "unknown") -> str:
    text = str(value or "").strip()
    if not text:
        return fallback
    sanitized = _HOST_INVENTORY_VALUE_RE.sub("_", text).strip("._:+-")
    return (sanitized or fallback)[:80]


def hermes_worker_preflight() -> str:
    task_id = HERMES_WORKER_PREFLIGHT
    try:
        uname = os.uname()
    except AttributeError:
        system = sys.platform
        kernel_release = "unknown"
        machine = "unknown"
        nodename = ""
    else:
        system = uname.sysname
        kernel_release = uname.release
        machine = uname.machine
        nodename = uname.nodename

    host_id = (
        hashlib.sha256(nodename.encode("utf-8", errors="ignore")).hexdigest()[:12]
        if nodename
        else "unknown"
    )
    python_version = ".".join(str(part) for part in sys.version_info[:3])
    tool_lines = [
        f"tool_{tool}=present" if shutil.which(tool) else f"tool_{tool}=missing"
        for tool in ("python3", "git", "gh", "codex")
    ]
    status_lines = [
        "inventory_schema=hermes_worker_preflight_v1",
        "report_mode=read_only",
        f"host_id_sha256_12={host_id}",
        f"system={_sanitized_host_inventory_value(system)}",
        f"kernel_release={_sanitized_host_inventory_value(kernel_release)}",
        f"machine={_sanitized_host_inventory_value(machine)}",
        f"python_version={_sanitized_host_inventory_value(python_version)}",
        f"runner_root_exists={str(ROOT.exists()).lower()}",
        *tool_lines,
    ]
    return _maintenance_report("DONE", task_id, status_lines, "met")


_PRIVATE_MEMORY_HEALTHCHECK_REPORT_KEYS = (
    "schema",
    "status",
    "db_configured",
    "db_openable",
    "integrity_ok",
    "schema_present",
    "table_count",
    "writable_when_requested",
    "heartbeat_ok",
    "error_class",
    "next_operator_action",
)
_PRIVATE_MEMORY_UNSAFE_VALUE_RE = re.compile(
    r"(?i)(/|\\|file:|\.sqlite\b|\.db\b|secret|token|password|credential|drive|"
    r"private_memory_[a-z_]*heartbeat|select\s|create\s+table)"
)
_HERMES_BRIDGE_SAFE_STATUS_VALUES = frozenset({"DONE", "BLOCKED"})
GRAPHIFY_RUNTIME_APPROVAL = "install_graphify_runtime_v1"
UV_PINNED_VERSION = "0.11.24"
GRAPHIFY_PINNED_VERSION = "0.8.44"
GRAPHIFY_SMOKE_TIMEOUT_SECONDS = 45
GRAPHIFY_RUNTIME_COMMAND_TIMEOUT_SECONDS = 120
GRAPHIFY_PACKAGE_TOOLING_TIMEOUT_SECONDS = 30
GRAPHIFY_USER_BOOTSTRAP_TIMEOUT_SECONDS = 120
GRAPHIFY_UV_PACKAGE_TOOLING_UNAVAILABLE_REASON = "graphify_python_package_tooling_unavailable"
GRAPHIFY_PIP_BREAK_SYSTEM_PACKAGES_FLAG = "--break-system-packages"
GRAPHIFY_TOOL_INSTALL_COMMAND = (
    "uv",
    "tool",
    "install",
    "--reinstall",
    f"graphifyy=={GRAPHIFY_PINNED_VERSION}",
)
GRAPHIFY_UV_TOOL_BIN_DIR_COMMAND = ("uv", "tool", "dir", "--bin")
GRAPHIFY_UV_TOOL_ROOT_DIR_COMMAND = ("uv", "tool", "dir")
GRAPHIFY_UV_USER_BOOTSTRAP_COMMAND = (
    "python",
    "-m",
    "pip",
    "install",
    "--user",
    "--disable-pip-version-check",
    "--no-input",
    f"uv=={UV_PINNED_VERSION}",
)
GRAPHIFY_CODEX_SKILL_INSTALL_COMMAND = (
    "graphify",
    "install",
    "--platform",
    "codex",
)
GRAPHIFY_HERMES_SKILL_INSTALL_COMMAND = (
    "graphify",
    "install",
    "--platform",
    "hermes",
)
GRAPHIFY_VERSION_COMMAND = ("graphify", "--version")
GRAPHIFY_INSTALL_HELP_COMMAND = ("graphify", "install", "--help")
GRAPHIFY_BUILD_HELP_COMMAND = ("graphify", "--help")
GRAPHIFY_PROFILE_ROOT_RELATIVE_PATHS = (
    Path(".codex") / "skills" / "graphify",
    Path(".codex") / "skills" / "graphify.md",
    Path(".hermes") / "skills" / "graphify",
    Path(".hermes") / "skills" / "graphify.md",
)
GRAPHIFY_VERSION_MARKER_FILENAME = ".graphify_version"
GRAPHIFY_UPSTREAM_COMMIT = "5d053721aba875156cf2a6ddd6953d8beee98147"
GRAPHIFY_RUNTIME_UNEXPECTED_FAILURE_REASON = "graphify_runtime_unexpected_failure"
GRAPHIFY_COMMAND_PERMISSION_REASON = "graphify_command_permission_denied"
GRAPHIFY_COMMAND_LAUNCH_REASON = "graphify_command_launch_failed"
GRAPHIFY_COMMAND_TIMEOUT_REASON = "graphify_command_timeout"
GRAPHIFY_UV_VERSION_MISMATCH_REASON = "graphify_uv_version_mismatch"
GRAPHIFY_UPSTREAM_PLATFORM_SKILL_RELATIVE_PATHS = {
    "aider": (Path(".aider") / "graphify" / "SKILL.md",),
    "amp": (Path(".config") / "agents" / "skills" / "graphify" / "SKILL.md",),
    "antigravity": (
        Path(".gemini") / "config" / "skills" / "graphify" / "SKILL.md",
    ),
    "antigravity-windows": (
        Path(".gemini") / "config" / "skills" / "graphify" / "SKILL.md",
    ),
    "claude": (Path(".claude") / "skills" / "graphify" / "SKILL.md",),
    "claw": (Path(".openclaw") / "skills" / "graphify" / "SKILL.md",),
    "codebuddy": (Path(".codebuddy") / "skills" / "graphify" / "SKILL.md",),
    "codex": (Path(".codex") / "skills" / "graphify" / "SKILL.md",),
    "copilot": (Path(".copilot") / "skills" / "graphify" / "SKILL.md",),
    "devin": (Path(".config") / "devin" / "skills" / "graphify" / "SKILL.md",),
    "droid": (Path(".factory") / "skills" / "graphify" / "SKILL.md",),
    "hermes": (Path(".hermes") / "skills" / "graphify" / "SKILL.md",),
    "kilo": (Path(".config") / "kilo" / "skills" / "graphify" / "SKILL.md",),
    "kiro": (Path(".kiro") / "skills" / "graphify" / "SKILL.md",),
    "kimi": (Path(".kimi") / "skills" / "graphify" / "SKILL.md",),
    "opencode": (
        Path(".config") / "opencode" / "skills" / "graphify" / "SKILL.md",
    ),
    "pi": (Path(".pi") / "agent" / "skills" / "graphify" / "SKILL.md",),
    "trae": (Path(".trae") / "skills" / "graphify" / "SKILL.md",),
    "trae-cn": (Path(".trae-cn") / "skills" / "graphify" / "SKILL.md",),
    "windows": (Path(".claude") / "skills" / "graphify" / "SKILL.md",),
}
GRAPHIFY_CLAUDE_CONFIG_PLATFORM_NAMES = frozenset(("claude", "windows"))


@dataclass(frozen=True)
class GraphifyProfileBackup:
    root: Path
    entries: tuple[tuple[Path, Path], ...]
    managed_paths: tuple[Path, ...]


def _private_memory_healthcheck_write_requested(body: str) -> tuple[bool, str | None]:
    payload = extract_task_block(body) or ""
    if not payload.strip():
        return False, None

    requested: bool | None = None
    for line in payload.splitlines():
        if "=" in line:
            raw_key, raw_value = line.split("=", 1)
        elif ":" in line:
            raw_key, raw_value = line.split(":", 1)
        else:
            continue
        key = raw_key.strip().lower().replace("-", "_").replace(" ", "_")
        if key not in {"request_write", "write_mode", "heartbeat_write"}:
            continue
        value = raw_value.strip().lower()
        if value in {"true", "yes", "1"}:
            requested = True
        elif value in {"false", "no", "0"}:
            requested = False
        else:
            return False, "invalid_write_request_value"

    return bool(requested), None


def _private_memory_report_lines(report: dict[str, object]) -> tuple[list[str], str | None]:
    if not isinstance(report, dict):
        return [], "invalid_connector_report"
    unexpected_keys = set(report) - set(_PRIVATE_MEMORY_HEALTHCHECK_REPORT_KEYS)
    if unexpected_keys:
        return [], "unsafe_connector_report_key"

    lines: list[str] = []
    for key in _PRIVATE_MEMORY_HEALTHCHECK_REPORT_KEYS:
        value = report.get(key)
        if isinstance(value, bool):
            text = "true" if value else "false"
        elif isinstance(value, int):
            text = str(value)
        elif value is None:
            text = "none"
        elif isinstance(value, str):
            text = value
        else:
            return [], "invalid_connector_report_value"
        if _PRIVATE_MEMORY_UNSAFE_VALUE_RE.search(text):
            return [], "privacy_violation"
        lines.append(f"private_memory_{key}={text}")
    return lines, None


def private_memory_healthcheck(body: str = "") -> str:
    task_id = PRIVATE_MEMORY_HEALTHCHECK
    request_write, reason = _private_memory_healthcheck_write_requested(body)
    if reason is not None:
        return _maintenance_report("BLOCKED", task_id, [f"reason={reason}"], "not_met")

    if request_write:
        connector_report = write_public_heartbeat(
            "runner-private-memory-healthcheck-v0",
            source="runner-maintenance",
            env=os.environ,
        )
    else:
        connector_report = healthcheck_private_memory(env=os.environ)

    status_lines, reason = _private_memory_report_lines(connector_report)
    if reason is not None:
        return _maintenance_report("BLOCKED", task_id, [f"reason={reason}"], "not_met")

    status_lines.insert(
        0,
        f"private_memory_write_requested={'true' if request_write else 'false'}",
    )
    if connector_report.get("status") == "DONE":
        return _maintenance_report("DONE", task_id, status_lines, "met")
    status_lines.append("reason=private_memory_healthcheck_not_ready")
    return _maintenance_report("BLOCKED", task_id, status_lines, "not_met")


_RUNNER_CODEX_PRIMARY_HEALTH_INPUT_FIELDS = frozenset(
    (
        "Mode",
        "Maintenance Task ID",
        "Repository",
        "Expected Main SHA",
    )
)
_RUNNER_CODEX_PRIMARY_HEALTH_APPROVAL_FIELDS = frozenset(
    ("Approval Reference", "Operator Approval")
)
_RUNNER_CODEX_PRIMARY_HEALTH_PROMPT = (
    "Return exactly CODEX_HEALTH_OK. Do not inspect, create, modify, or delete "
    "files. Do not run tools."
)
_RUNNER_CODEX_PRIMARY_HEALTH_VERDICTS = frozenset(
    (
        "CODEX_HEALTHY",
        "CODEX_USAGE_LIMIT",
        "CODEX_AUTH_FAILURE",
        "CODEX_PROVIDER_OUTAGE",
        "CODEX_EXECUTABLE_UNAVAILABLE",
        "CODEX_ROUTE_UNAVAILABLE",
        "CODEX_RESPONSE_INVALID",
        "UNKNOWN_FAIL_CLOSED",
    )
)
_RUNNER_CODEX_USAGE_MARKERS = (
    "usage limit",
    "rate limit",
    "quota",
    "insufficient_quota",
    "limit reached",
)
_RUNNER_CODEX_AUTH_MARKERS = (
    "authentication failed",
    "authentication required",
    "authorization failed",
    "invalid api key",
    "invalid_api_key",
    "not logged in",
    "login required",
    "unauthorized",
)
_RUNNER_CODEX_PROVIDER_MARKERS = (
    "provider unavailable",
    "temporarily unavailable",
    "service unavailable",
    "internal server error",
    "upstream error",
    "bad gateway",
    "gateway timeout",
)
_RUNNER_CODEX_RETRY_AT_RE = re.compile(
    r"(?i)\b(?:reset|retry|try again)(?:\s+(?:at|after))?\s*[:=]?\s*"
    r"(?P<timestamp>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2}))\b"
)


def _runner_codex_primary_health_input(
    body: str,
) -> tuple[dict[str, str] | None, str | None]:
    parsed: dict[str, str] = {}
    metadata = _metadata_before_task(body).strip()
    if not metadata:
        return None, "codex_primary_health_required_input_missing"
    for raw_line in metadata.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(
            r"(?P<field>[A-Za-z][A-Za-z0-9 ]*):\s*(?P<value>\S(?:.*\S)?)",
            line,
        )
        if match is None:
            return None, "codex_primary_health_noncanonical_input"
        field = match.group("field")
        if field not in (
            _RUNNER_CODEX_PRIMARY_HEALTH_INPUT_FIELDS
            | _RUNNER_CODEX_PRIMARY_HEALTH_APPROVAL_FIELDS
        ):
            return None, "codex_primary_health_unknown_input_field"
        if field in parsed:
            return None, "codex_primary_health_duplicate_input_field"
        parsed[field] = match.group("value")
    if not _RUNNER_CODEX_PRIMARY_HEALTH_INPUT_FIELDS <= set(parsed):
        return None, "codex_primary_health_required_input_missing"
    if _RUNNER_CODEX_PRIMARY_HEALTH_APPROVAL_FIELDS <= set(parsed):
        return None, "codex_primary_health_duplicate_input_field"
    if parsed["Mode"] != RUNTIME_MAINTENANCE_MODE:
        return None, "codex_primary_health_mode_mismatch"
    if parsed["Maintenance Task ID"] != RUNNER_CODEX_PRIMARY_HEALTH_PROBE:
        return None, "codex_primary_health_task_id_mismatch"
    if parsed["Repository"] != REPO:
        return None, "codex_primary_health_repository_mismatch"
    if re.fullmatch(r"[0-9a-f]{40}", parsed["Expected Main SHA"]) is None:
        return None, "codex_primary_health_expected_main_sha_invalid"
    return parsed, None


def _runner_codex_primary_health_report(
    verdict: str,
    *,
    expected_current_sha_equal: bool = False,
    checkout_clean: bool = False,
    executable_available: bool = False,
    auth_binding_present: bool = False,
    auth_mode: str = "chatgpt",
    selected_model: str | None = None,
    retry_at: str | None = None,
    mutation_performed: bool = False,
) -> str:
    if verdict not in _RUNNER_CODEX_PRIMARY_HEALTH_VERDICTS:
        verdict = "UNKNOWN_FAIL_CLOSED"
    status_lines = [
        f"schema={RUNNER_CODEX_PRIMARY_HEALTH_SCHEMA}",
        "expected_current_sha_equal="
        + str(expected_current_sha_equal).lower(),
        f"checkout_clean={str(checkout_clean).lower()}",
        f"executable_available={str(executable_available).lower()}",
        f"auth_binding_present={str(auth_binding_present).lower()}",
        f"auth_mode={auth_mode}",
    ]
    if selected_model is not None:
        status_lines.append(f"selected_model={selected_model}")
    status_lines.extend(
        (
            f"verdict={verdict}",
            f"retry_at={retry_at or 'none'}",
            "fallback_invoked=false",
            f"mutation_performed={str(mutation_performed).lower()}",
        )
    )
    healthy = verdict == "CODEX_HEALTHY"
    return _maintenance_report(
        "DONE" if healthy else "BLOCKED",
        RUNNER_CODEX_PRIMARY_HEALTH_PROBE,
        status_lines,
        "met" if healthy else "not_met",
    )


def _runner_codex_primary_executable(
    environment: Mapping[str, str],
) -> str | None:
    if not pinned_codex_recovery_marker_present(environment):
        return None
    try:
        executable = pinned_codex_runtime_path(environment)
        candidate = Path(executable)
        if (
            not candidate.is_absolute()
            or not candidate.is_file()
            or not os.access(candidate, os.X_OK)
        ):
            return None
    except (CodexRuntimeRecoveryError, OSError, subprocess.SubprocessError):
        return None
    return str(candidate)


def _runner_codex_primary_auth_home(
    environment: Mapping[str, str],
) -> Path | None:
    home_text = environment.get("HOME", "").strip()
    if not home_text:
        return None
    home = Path(home_text).expanduser()
    if not home.is_absolute():
        return None
    codex_home = home / ".codex"
    auth_file = codex_home / "auth.json"
    try:
        if codex_home.is_symlink() or auth_file.is_symlink():
            return None
        codex_stat = codex_home.stat()
        auth_stat = auth_file.stat()
    except OSError:
        return None
    uid = os.getuid()
    if (
        not stat.S_ISDIR(codex_stat.st_mode)
        or not stat.S_ISREG(auth_stat.st_mode)
        or codex_stat.st_uid != uid
        or auth_stat.st_uid != uid
        or stat.S_IMODE(codex_stat.st_mode) & 0o077
        or stat.S_IMODE(auth_stat.st_mode) & 0o077
    ):
        return None
    return codex_home


def _runner_codex_primary_retry_at(output: str) -> str | None:
    match = _RUNNER_CODEX_RETRY_AT_RE.search(output or "")
    if match is None:
        return None
    timestamp = match.group("timestamp")
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return timestamp


def _runner_codex_primary_failure_verdict(exit_code: int, output: str) -> str:
    lowered = (output or "").lower()
    availability_failure = codex_failure_allows_secondary(exit_code, output)
    if any(marker in lowered for marker in _RUNNER_CODEX_USAGE_MARKERS):
        return "CODEX_USAGE_LIMIT"
    if any(marker in lowered for marker in _RUNNER_CODEX_AUTH_MARKERS):
        return "CODEX_AUTH_FAILURE"
    if availability_failure or any(
        marker in lowered for marker in _RUNNER_CODEX_PROVIDER_MARKERS
    ):
        return "CODEX_PROVIDER_OUTAGE"
    return "UNKNOWN_FAIL_CLOSED"


def runner_codex_primary_health_probe(body: str = "") -> str:
    parsed, reason = _runner_codex_primary_health_input(body)
    if reason is not None or parsed is None:
        return _runner_codex_primary_health_report("CODEX_ROUTE_UNAVAILABLE")

    task_id = RUNNER_CODEX_PRIMARY_HEALTH_PROBE
    registered_checkout, checkout_report = _registered_skeleton_checkout(task_id)
    if checkout_report is not None or registered_checkout is None:
        return _runner_codex_primary_health_report("CODEX_ROUTE_UNAVAILABLE")
    if _verify_skeleton_checkout_present(task_id, registered_checkout) is not None:
        return _runner_codex_primary_health_report("CODEX_ROUTE_UNAVAILABLE")

    checkout_path = registered_checkout.checkout_path
    preflight_lines = list(registered_checkout.status_lines)
    if _read_skeleton_origin(task_id, registered_checkout, preflight_lines) is not None:
        return _runner_codex_primary_health_report("CODEX_ROUTE_UNAVAILABLE")
    if _read_skeleton_current_branch(task_id, checkout_path, preflight_lines) is not None:
        return _runner_codex_primary_health_report("CODEX_ROUTE_UNAVAILABLE")
    if _read_skeleton_clean_state(task_id, checkout_path, preflight_lines) is not None:
        return _runner_codex_primary_health_report(
            "CODEX_ROUTE_UNAVAILABLE", checkout_clean=False
        )
    current_sha, sha_report = _read_skeleton_sha(
        task_id,
        checkout_path,
        "HEAD",
        preflight_lines,
        "read_checkout_head",
    )
    expected_sha = parsed["Expected Main SHA"]
    sha_equal = sha_report is None and current_sha == expected_sha
    if not sha_equal:
        return _runner_codex_primary_health_report(
            "CODEX_ROUTE_UNAVAILABLE",
            expected_current_sha_equal=False,
            checkout_clean=True,
        )

    authority_environment = dict(os.environ)
    executable = _runner_codex_primary_executable(authority_environment)
    if executable is None:
        return _runner_codex_primary_health_report(
            "CODEX_EXECUTABLE_UNAVAILABLE",
            expected_current_sha_equal=True,
            checkout_clean=True,
        )
    try:
        selected_model = selected_codex_model()
        auth_mode = selected_primary_codex_auth_mode(authority_environment)
        if auth_mode == CODEX_AUTH_MODE_OPENAI_API:
            child_environment = prepare_primary_codex_environment(
                authority_environment,
                authority_environment=authority_environment,
            )
        else:
            auth_home = _runner_codex_primary_auth_home(authority_environment)
            if auth_home is None:
                return _runner_codex_primary_health_report(
                    "CODEX_AUTH_FAILURE",
                    expected_current_sha_equal=True,
                    checkout_clean=True,
                    executable_available=True,
                    auth_mode=auth_mode,
                    selected_model=selected_model,
                )
            child_environment = sanitize_codegen_child_environment(
                authority_environment,
                authority_environment={},
            )
            child_environment["CODEX_HOME"] = str(auth_home)
    except RegisteredCredentialRuntimeError:
        return _runner_codex_primary_health_report(
            "CODEX_AUTH_FAILURE",
            expected_current_sha_equal=True,
            checkout_clean=True,
            executable_available=True,
            auth_mode="openai_api",
            selected_model=selected_model,
        )
    except (OSError, RuntimeError, ValueError):
        return _runner_codex_primary_health_report(
            "CODEX_ROUTE_UNAVAILABLE",
            expected_current_sha_equal=True,
            checkout_clean=True,
            executable_available=True,
            auth_mode=locals().get("auth_mode", "unknown"),
            selected_model=locals().get("selected_model"),
        )

    environment_token = _RUN_COMMAND_ENV_OVERRIDE.set(child_environment)
    try:
        try:
            help_code, help_output = run_command(
                [executable, "exec", "--help"],
                cwd=checkout_path,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError):
            return _runner_codex_primary_health_report(
                "CODEX_ROUTE_UNAVAILABLE",
                expected_current_sha_equal=True,
                checkout_clean=True,
                executable_available=True,
                auth_binding_present=True,
                selected_model=selected_model,
            )
        required_help_markers = (
            "--sandbox",
            "read-only",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
        )
        if help_code != 0 or not all(
            marker in help_output for marker in required_help_markers
        ):
            return _runner_codex_primary_health_report(
                "CODEX_ROUTE_UNAVAILABLE",
                expected_current_sha_equal=True,
                checkout_clean=True,
                executable_available=True,
                auth_binding_present=True,
                selected_model=selected_model,
            )

        command = [
            executable,
            "exec",
            "--sandbox",
            "read-only",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--color",
            "never",
        ]
        if selected_model is not None:
            command.extend(("--model", selected_model))
        command.extend(("--cd", str(checkout_path), "-"))
        try:
            provider_code, provider_output = run_command(
                command,
                cwd=checkout_path,
                timeout=RUNNER_CODEX_PRIMARY_HEALTH_TIMEOUT_SECONDS,
                input=_RUNNER_CODEX_PRIMARY_HEALTH_PROMPT,
            )
        except subprocess.TimeoutExpired:
            provider_code, provider_output = -1, "provider unavailable"
        except (OSError, subprocess.SubprocessError):
            provider_code, provider_output = -1, ""
    finally:
        _RUN_COMMAND_ENV_OVERRIDE.reset(environment_token)

    retry_at: str | None = None
    if provider_code == 0:
        verdict = (
            "CODEX_HEALTHY"
            if final_codex_answer(provider_output) == RUNNER_CODEX_PRIMARY_HEALTH_TOKEN
            else "CODEX_RESPONSE_INVALID"
        )
    else:
        verdict = _runner_codex_primary_failure_verdict(
            provider_code, provider_output
        )
        retry_at = _runner_codex_primary_retry_at(provider_output)

    postflight_lines: list[str] = []
    post_sha, post_sha_report = _read_skeleton_sha(
        task_id,
        checkout_path,
        "HEAD",
        postflight_lines,
        "reread_checkout_head",
    )
    post_clean_report = _read_skeleton_clean_state(
        task_id, checkout_path, postflight_lines
    )
    final_sha_equal = post_sha_report is None and post_sha == expected_sha
    final_clean = post_clean_report is None
    mutation_performed = not final_sha_equal or not final_clean
    if mutation_performed:
        verdict = "UNKNOWN_FAIL_CLOSED"
        retry_at = None

    return _runner_codex_primary_health_report(
        verdict,
        expected_current_sha_equal=final_sha_equal,
        checkout_clean=final_clean,
        executable_available=True,
        auth_binding_present=True,
        auth_mode=auth_mode,
        selected_model=selected_model,
        retry_at=retry_at,
        mutation_performed=mutation_performed,
    )


def private_memory_phase_a_inventory(body: str = "") -> str:
    result = execute_private_memory_phase_a_inventory(
        body,
        env=os.environ,
        extract_task_block=extract_task_block,
    )
    payload: dict[str, object] = {}
    for line in result.lines:
        if line.count("=") != 1:
            return _maintenance_report(
                "BLOCKED",
                PRIVATE_MEMORY_PHASE_A_INVENTORY,
                ["reason=invalid_inventory_receipt"],
                "not_met",
            )
        key, value = line.split("=", 1)
        if key.endswith("_count"):
            try:
                payload[key] = int(value)
            except ValueError:
                return _maintenance_report(
                    "BLOCKED",
                    PRIVATE_MEMORY_PHASE_A_INVENTORY,
                    ["reason=invalid_inventory_receipt"],
                    "not_met",
                )
        elif value in {"true", "false"}:
            payload[key] = value == "true"
        else:
            payload[key] = value
    for category in PRIVATE_MEMORY_INVENTORY_CATEGORIES:
        payload.setdefault(f"{category}_count", 0)
    guard_payload = {
        ("excluded_sensitive_like_count" if key == "excluded_secret_like_count" else key): value
        for key, value in payload.items()
    }
    try:
        validate_public_safe_payload(guard_payload)
    except (TypeError, ValueError):
        return _maintenance_report(
            "BLOCKED",
            PRIVATE_MEMORY_PHASE_A_INVENTORY,
            ["reason=inventory_public_payload_not_safe"],
            "not_met",
        )
    return _maintenance_report(
        result.status,
        PRIVATE_MEMORY_PHASE_A_INVENTORY,
        result.lines,
        result.success_criteria,
    )


def _hermes_bridge_step_status(report: object) -> str:
    if not isinstance(report, dict):
        return "BLOCKED"
    status = report.get("status")
    if status in _HERMES_BRIDGE_SAFE_STATUS_VALUES:
        return str(status)
    return "BLOCKED"


def _hermes_bridge_exception_report(task_id: str) -> str:
    return _maintenance_report(
        "BLOCKED",
        task_id,
        [
            "hermes_bridge_status=BLOCKED",
            "orient_status=BLOCKED",
            "blocked_write_status=BLOCKED",
            "gated_heartbeat_status=BLOCKED",
            "gated_note_status=BLOCKED",
            "public_safe_report_ok=true",
            "error_class=HermesBridgeException",
            "next_operator_action=safe_operator_review",
        ],
        "not_met",
    )


def hermes_private_memory_bridge_check() -> str:
    task_id = HERMES_PRIVATE_MEMORY_BRIDGE_CHECK
    try:
        orient_report = orient_hermes_private_memory(env=os.environ)
        blocked_write_report = write_hermes_private_memory_heartbeat(
            "synthetic-runner-hermes-bridge-blocked-write-v0",
            env=os.environ,
        )
        gated_heartbeat_report = write_hermes_private_memory_heartbeat(
            "synthetic-runner-hermes-bridge-heartbeat-v0",
            write_enabled=True,
            env=os.environ,
        )
        gated_note_report = record_hermes_private_memory_note(
            "synthetic-runner-hermes-bridge-note-v0",
            "runner bridge check",
            write_enabled=True,
            env=os.environ,
        )
    except Exception:
        return _hermes_bridge_exception_report(task_id)

    orient_status = _hermes_bridge_step_status(orient_report)
    blocked_write_status = _hermes_bridge_step_status(blocked_write_report)
    gated_heartbeat_status = _hermes_bridge_step_status(gated_heartbeat_report)
    gated_note_status = _hermes_bridge_step_status(gated_note_report)
    bridge_status = (
        "DONE"
        if blocked_write_status == "BLOCKED"
        and gated_heartbeat_status == "DONE"
        and gated_note_status == "DONE"
        else "BLOCKED"
    )
    next_operator_action = "none" if bridge_status == "DONE" else "safe_operator_review"
    return _maintenance_report(
        bridge_status,
        task_id,
        [
            f"hermes_bridge_status={bridge_status}",
            f"orient_status={orient_status}",
            f"blocked_write_status={blocked_write_status}",
            f"gated_heartbeat_status={gated_heartbeat_status}",
            f"gated_note_status={gated_note_status}",
            "public_safe_report_ok=true",
            "error_class=none",
            f"next_operator_action={next_operator_action}",
        ],
        "met" if bridge_status == "DONE" else "not_met",
    )


def _graphify_private_snapshot_parent() -> Path:
    configured = os.environ.get("SKELETON_GRAPHIFY_RECOVERY_ROOT")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".local" / "state" / "skeleton" / "graphify-recovery"


def _graphify_existing_version_marker_paths(home: Path | None = None) -> tuple[Path, ...]:
    profile_home = home or Path.home()
    markers: list[Path] = []
    seen: set[Path] = set()
    for skill_relative_paths in GRAPHIFY_UPSTREAM_PLATFORM_SKILL_RELATIVE_PATHS.values():
        for skill_relative_path in skill_relative_paths:
            skill_path = profile_home / skill_relative_path
            marker = skill_path.parent / GRAPHIFY_VERSION_MARKER_FILENAME
            if marker in seen:
                continue
            if skill_path.exists() or skill_path.is_symlink():
                markers.append(marker)
                seen.add(marker)
    claude_config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    if claude_config_dir:
        skill_path = (
            Path(claude_config_dir).expanduser()
            / "skills"
            / "graphify"
            / "SKILL.md"
        )
        marker = skill_path.parent / GRAPHIFY_VERSION_MARKER_FILENAME
        if marker not in seen and (skill_path.exists() or skill_path.is_symlink()):
            markers.append(marker)
    return tuple(markers)


def _graphify_managed_profile_paths(home: Path | None = None) -> tuple[Path, ...]:
    profile_home = home or Path.home()
    root_paths = tuple(
        profile_home / relative_path
        for relative_path in GRAPHIFY_PROFILE_ROOT_RELATIVE_PATHS
    )
    return (*root_paths, *_graphify_existing_version_marker_paths(profile_home))


def _graphify_existing_version_marker_count(home: Path | None = None) -> int:
    return len(_graphify_existing_version_marker_paths(home))


def _path_contains_symlink(path: Path) -> bool:
    if path.is_symlink():
        return True
    if not path.is_dir():
        return False
    try:
        return any(child.is_symlink() for child in path.rglob("*"))
    except OSError:
        return True


def _path_has_existing_symlink_parent(path: Path) -> bool:
    home = Path.home()
    current = path.parent
    while current != current.parent:
        if current.exists() and current.is_symlink():
            return True
        if current == home:
            return False
        current = current.parent
    return False


def _remove_graphify_profile_path(path: Path) -> bool:
    try:
        if path.is_symlink() or path.is_file():
            path.unlink()
            return True
        if path.is_dir():
            shutil.rmtree(path)
            return True
        return True
    except OSError:
        return False


def _copy_graphify_profile_path(source: Path, destination: Path) -> bool:
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_file():
            shutil.copy2(source, destination)
            return True
        if source.is_dir():
            shutil.copytree(source, destination, copy_function=shutil.copy2)
            return True
        return False
    except OSError:
        return False


def _existing_graphify_profile_paths(paths: tuple[Path, ...]) -> tuple[Path, ...]:
    existing = [path for path in paths if path.exists() or path.is_symlink()]
    roots = [
        path
        for path in existing
        if path.name == "graphify.md"
        or (path.name == "graphify" and path.parent.name == "skills")
    ]
    filtered: list[Path] = []
    for path in existing:
        if any(root != path and _path_is_relative_to(path, root) for root in roots):
            continue
        filtered.append(path)
    return tuple(filtered)


def _backup_graphify_profiles() -> tuple[GraphifyProfileBackup | None, str, int]:
    managed_paths = _graphify_managed_profile_paths()
    for path in managed_paths:
        if _path_has_existing_symlink_parent(path) or (
            path.exists() and _path_contains_symlink(path)
        ):
            return None, "unsafe_symlink", 0

    try:
        parent = _graphify_private_snapshot_parent()
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        parent.chmod(0o700)
        backup_root = Path(
            tempfile.mkdtemp(prefix="snapshot-", dir=str(parent))
        )
        backup_root.chmod(0o700)
    except OSError:
        return None, "backup_root_failed", 0

    entries: list[tuple[Path, Path]] = []
    for index, path in enumerate(_existing_graphify_profile_paths(managed_paths)):
        destination = backup_root / str(index)
        if not _copy_graphify_profile_path(path, destination):
            shutil.rmtree(backup_root, ignore_errors=True)
            return None, "backup_copy_failed", len(entries)
        entries.append((path, destination))
    return GraphifyProfileBackup(backup_root, tuple(entries), managed_paths), "created", len(entries)


def _restore_graphify_profiles(backup: GraphifyProfileBackup) -> str:
    backed_up_paths = {path for path, _backup_path in backup.entries}
    for path in sorted(backup.managed_paths, key=lambda item: len(item.parts), reverse=True):
        if path.exists() or path.is_symlink():
            if not _remove_graphify_profile_path(path):
                return "failed"
    for path, backup_path in backup.entries:
        if path in backed_up_paths and not _copy_graphify_profile_path(backup_path, path):
            return "failed"
    return "restored"


def _restore_graphify_profiles_safely(backup: GraphifyProfileBackup) -> str:
    try:
        return _restore_graphify_profiles(backup)
    except Exception:
        return "failed"


def _graphify_runtime_blocked_report(
    status_lines: list[str],
    reason: str,
    rollback_status: str = "not_needed",
) -> str:
    return _maintenance_report(
        "BLOCKED",
        INSTALL_GRAPHIFY_RUNTIME,
        [*status_lines, f"rollback_status={rollback_status}", f"reason={reason}"],
        "not_met",
    )


def _graphify_python_executable() -> Path | None:
    executable = Path(sys.executable).expanduser()
    if not executable.is_absolute():
        return None
    try:
        resolved = executable.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_file() or not os.access(resolved, os.X_OK):
        return None
    return resolved


def _graphify_user_scripts_dir() -> Path | None:
    raw_path = sysconfig.get_path("scripts", f"{os.name}_user")
    if not raw_path:
        return None
    scripts_dir = Path(raw_path).expanduser()
    if not scripts_dir.is_absolute():
        return None
    try:
        return scripts_dir.resolve(strict=False)
    except OSError:
        return None


def _graphify_validate_executable(path: Path, expected_parent: Path | None = None) -> Path | None:
    if not path.is_absolute():
        return None
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return None
    if expected_parent is not None:
        expected_resolved = expected_parent.resolve(strict=False)
        if not _path_is_relative_to(resolved, expected_resolved):
            return None
    if not resolved.is_file() or not os.access(resolved, os.X_OK):
        return None
    return resolved


def _graphify_resolve_path_executable(command_name: str) -> Path | None:
    resolved = shutil.which(command_name)
    if resolved is None:
        return None
    return _graphify_validate_executable(Path(resolved).expanduser())


def _graphify_resolve_user_script(command_name: str) -> Path | None:
    scripts_dir = _graphify_user_scripts_dir()
    if scripts_dir is None:
        return None
    candidates = [scripts_dir / command_name]
    if os.name == "nt" and not command_name.lower().endswith(".exe"):
        candidates.append(scripts_dir / f"{command_name}.exe")
    for candidate in candidates:
        executable = _graphify_validate_executable(candidate, scripts_dir)
        if executable is not None:
            return executable
    return None


def _graphify_command_with_executable(command: tuple[str, ...], executable: Path) -> list[str]:
    return [str(executable), *command[1:]]


def _run_graphify_python_command(
    command: list[str],
    *,
    timeout: int,
    cwd: str | Path | None = None,
) -> tuple[int | None, str, str | None]:
    try:
        result = subprocess.run(
            command,
            cwd=str(cwd) if cwd is not None else None,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={
                **os.environ,
                "PIP_DISABLE_PIP_VERSION_CHECK": "1",
                "PIP_NO_INPUT": "1",
            },
        )
    except subprocess.TimeoutExpired:
        return None, "", GRAPHIFY_COMMAND_TIMEOUT_REASON
    except Exception as error:
        return None, "", _graphify_command_exception_reason(
            error,
            GRAPHIFY_UV_PACKAGE_TOOLING_UNAVAILABLE_REASON,
        )
    return result.returncode, result.stdout + result.stderr, None


def _graphify_python_package_tooling_preflight(status_lines: list[str]) -> str | None:
    python_executable = _graphify_python_executable()
    if python_executable is None:
        status_lines.append("step=verify_python_package_tooling status=failed")
        return GRAPHIFY_UV_PACKAGE_TOOLING_UNAVAILABLE_REASON
    command = [str(python_executable), "-m", "pip", "--version"]
    code, _output, reason = _run_graphify_python_command(
        command,
        timeout=GRAPHIFY_PACKAGE_TOOLING_TIMEOUT_SECONDS,
        cwd=ROOT,
    )
    if reason is not None or code != 0:
        status_lines.append("step=verify_python_package_tooling status=failed")
        return reason or GRAPHIFY_UV_PACKAGE_TOOLING_UNAVAILABLE_REASON
    status_lines.append("step=verify_python_package_tooling status=done")
    return None


def _graphify_pip_failure_is_externally_managed(output: str) -> bool:
    normalized = output.lower()
    return "externally-managed-environment" in normalized or (
        "externally managed" in normalized
        and GRAPHIFY_PIP_BREAK_SYSTEM_PACKAGES_FLAG in normalized
    )


def _graphify_uv_user_bootstrap_command(
    python_executable: Path,
    *,
    use_break_system_packages: bool,
) -> list[str]:
    command = [str(python_executable), *GRAPHIFY_UV_USER_BOOTSTRAP_COMMAND[1:]]
    if not use_break_system_packages:
        return command
    insert_at = len(command) - 1
    return [
        *command[:insert_at],
        GRAPHIFY_PIP_BREAK_SYSTEM_PACKAGES_FLAG,
        *command[insert_at:],
    ]


def _graphify_bootstrap_uv(status_lines: list[str]) -> tuple[Path | None, str | None]:
    reason = _graphify_python_package_tooling_preflight(status_lines)
    if reason is not None:
        return None, reason
    python_executable = _graphify_python_executable()
    if python_executable is None:
        status_lines.append("step=bootstrap_pinned_uv_tool status=failed")
        return None, GRAPHIFY_UV_PACKAGE_TOOLING_UNAVAILABLE_REASON
    code, output, reason = _run_graphify_python_command(
        _graphify_uv_user_bootstrap_command(
            python_executable,
            use_break_system_packages=False,
        ),
        timeout=GRAPHIFY_USER_BOOTSTRAP_TIMEOUT_SECONDS,
        cwd=ROOT,
    )
    if reason is not None or code != 0:
        if reason is not None or not _graphify_pip_failure_is_externally_managed(output):
            status_lines.append("step=bootstrap_pinned_uv_tool status=failed")
            return None, reason or "graphify_uv_bootstrap_failed"
        status_lines.append("step=bootstrap_pinned_uv_tool status=externally_managed")
        code, _fallback_output, reason = _run_graphify_python_command(
            _graphify_uv_user_bootstrap_command(
                python_executable,
                use_break_system_packages=True,
            ),
            timeout=GRAPHIFY_USER_BOOTSTRAP_TIMEOUT_SECONDS,
            cwd=ROOT,
        )
        if reason is not None or code != 0:
            status_lines.append("step=bootstrap_pinned_uv_tool_fallback status=failed")
            return None, reason or "graphify_uv_bootstrap_failed"
        status_lines.append("step=bootstrap_pinned_uv_tool_fallback status=done")
    uv_executable = _graphify_resolve_user_script("uv")
    if uv_executable is None:
        status_lines.append("step=resolve_pinned_uv_tool status=failed")
        return None, "graphify_tool_command_unavailable"
    status_lines.extend(
        (
            "step=bootstrap_pinned_uv_tool status=done",
            "step=resolve_pinned_uv_tool status=done",
        )
    )
    return uv_executable, None


def _graphify_parse_uv_tool_dir_output(output: str) -> Path | None:
    lines = output.splitlines()
    if len(lines) != 1:
        return None
    raw_path = lines[0]
    if not raw_path or raw_path.strip() != raw_path:
        return None
    path = Path(raw_path)
    if not path.is_absolute():
        return None
    try:
        return path.resolve(strict=False)
    except OSError:
        return None


def _graphify_resolve_uv_tool_dir(
    uv_executable: Path,
    command: tuple[str, ...],
) -> tuple[Path | None, str | None]:
    code, output, reason = _run_graphify_runtime_command(
        _graphify_command_with_executable(command, uv_executable),
        command_unavailable_reason="graphify_tool_command_unavailable",
        cwd=ROOT,
    )
    if reason is not None:
        return None, reason
    if code != 0:
        return None, "graphify_tool_command_unavailable"
    path = _graphify_parse_uv_tool_dir_output(output)
    if path is None:
        return None, "graphify_tool_command_unavailable"
    return path, None


def _graphify_resolve_uv_tool_graphify(
    uv_tool_bin_dir: Path,
    uv_tool_root_dir: Path,
) -> Path | None:
    candidates = [uv_tool_bin_dir / "graphify"]
    if os.name == "nt":
        candidates.append(uv_tool_bin_dir / "graphify.exe")
    for candidate in candidates:
        if not candidate.is_absolute():
            continue
        try:
            candidate_resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if os.name != "nt" and candidate.is_symlink():
            try:
                root_resolved = uv_tool_root_dir.resolve(strict=False)
            except OSError:
                continue
            if not _path_is_relative_to(candidate_resolved, root_resolved):
                continue
            if candidate_resolved.is_file() and os.access(candidate_resolved, os.X_OK):
                return candidate_resolved
            continue
        executable = _graphify_validate_executable(candidate, uv_tool_bin_dir)
        if executable is not None:
            return executable
    return None


def _graphify_resolve_graphify_cli(
    status_lines: list[str], uv_executable: Path
) -> tuple[Path | None, str | None]:
    uv_tool_bin_dir, reason = _graphify_resolve_uv_tool_dir(
        uv_executable,
        GRAPHIFY_UV_TOOL_BIN_DIR_COMMAND,
    )
    if reason is not None or uv_tool_bin_dir is None:
        status_lines.append("step=resolve_graphify_tool_bin_dir status=failed")
        return None, reason or "graphify_cli_command_unavailable"
    status_lines.append("step=resolve_graphify_tool_bin_dir status=done")

    uv_tool_root_dir, reason = _graphify_resolve_uv_tool_dir(
        uv_executable,
        GRAPHIFY_UV_TOOL_ROOT_DIR_COMMAND,
    )
    if reason is not None or uv_tool_root_dir is None:
        status_lines.append("step=resolve_graphify_tool_root_dir status=failed")
        return None, reason or "graphify_cli_command_unavailable"
    status_lines.append("step=resolve_graphify_tool_root_dir status=done")

    graphify_executable = _graphify_resolve_uv_tool_graphify(
        uv_tool_bin_dir,
        uv_tool_root_dir,
    )
    if graphify_executable is None:
        status_lines.append("step=resolve_graphify_cli status=failed")
        return None, "graphify_cli_command_unavailable"
    status_lines.append("step=resolve_graphify_cli status=done")
    return graphify_executable, None


def _graphify_uv_version_is_exact(output: str) -> bool:
    return re.search(
        rf"(?m)^uv\s+{re.escape(UV_PINNED_VERSION)}(?:\s|$)",
        output,
    ) is not None


def _graphify_verify_uv_executable(executable: Path) -> tuple[bool, str | None]:
    code, output, reason = _run_graphify_runtime_command(
        [str(executable), "--version"],
        command_unavailable_reason="graphify_tool_command_unavailable",
        cwd=ROOT,
    )
    if reason is not None:
        return False, reason
    if code != 0 or not _graphify_uv_version_is_exact(output):
        return False, GRAPHIFY_UV_VERSION_MISMATCH_REASON
    return True, None


def _graphify_resolve_verified_uv(status_lines: list[str]) -> tuple[Path | None, str | None]:
    path_uv = _graphify_resolve_path_executable("uv")
    path_uv_reason: str | None = None
    if path_uv is not None:
        exact, path_uv_reason = _graphify_verify_uv_executable(path_uv)
        if exact:
            status_lines.extend(
                (
                    "step=verify_path_uv status=done",
                    "step=resolve_pinned_uv_tool status=done",
                )
            )
            return path_uv, None
        status_lines.append("step=verify_path_uv status=failed")

    user_uv = _graphify_resolve_user_script("uv")
    if user_uv is not None:
        exact, reason = _graphify_verify_uv_executable(user_uv)
        if exact:
            status_lines.extend(
                (
                    "step=verify_user_uv status=done",
                    "step=resolve_pinned_uv_tool status=done",
                )
            )
            return user_uv, None
        status_lines.append("step=verify_user_uv status=failed")
    else:
        status_lines.append("step=verify_user_uv status=missing")

    if path_uv is not None and path_uv_reason != GRAPHIFY_UV_VERSION_MISMATCH_REASON:
        return None, path_uv_reason

    uv_executable, reason = _graphify_bootstrap_uv(status_lines)
    if reason is not None or uv_executable is None:
        return None, reason or "graphify_tool_command_unavailable"
    exact, reason = _graphify_verify_uv_executable(uv_executable)
    if exact:
        status_lines.append("step=verify_bootstrapped_user_uv status=done")
        return uv_executable, None
    status_lines.append("step=verify_bootstrapped_user_uv status=failed")
    return None, reason or GRAPHIFY_UV_VERSION_MISMATCH_REASON


def _graphify_command_exception_reason(
    error: Exception, command_unavailable_reason: str
) -> str:
    if isinstance(error, subprocess.TimeoutExpired):
        return GRAPHIFY_COMMAND_TIMEOUT_REASON
    if isinstance(error, PermissionError):
        return GRAPHIFY_COMMAND_PERMISSION_REASON
    if isinstance(error, FileNotFoundError):
        return command_unavailable_reason
    if isinstance(error, (OSError, subprocess.SubprocessError)):
        return GRAPHIFY_COMMAND_LAUNCH_REASON
    return GRAPHIFY_RUNTIME_UNEXPECTED_FAILURE_REASON


def _run_graphify_runtime_command(
    command: list[str],
    *,
    command_unavailable_reason: str,
    cwd: str | Path | None = None,
    timeout: int = GRAPHIFY_RUNTIME_COMMAND_TIMEOUT_SECONDS,
) -> tuple[int | None, str, str | None]:
    try:
        code, output = run_command(command, cwd=cwd, timeout=timeout)
    except Exception as error:
        return None, "", _graphify_command_exception_reason(
            error,
            command_unavailable_reason,
        )
    return code, output, None


def _graphify_cli_contract_preflight(
    status_lines: list[str],
    graphify_executable: Path,
) -> str | None:
    checks = (
        (
            "verify_graphify_version",
            _graphify_command_with_executable(
                GRAPHIFY_VERSION_COMMAND,
                graphify_executable,
            ),
            lambda output: GRAPHIFY_PINNED_VERSION in output,
        ),
        (
            "verify_graphify_install_platform_help",
            _graphify_command_with_executable(
                GRAPHIFY_INSTALL_HELP_COMMAND,
                graphify_executable,
            ),
            lambda output: "--platform" in output,
        ),
        (
            "verify_graphify_folder_build_help",
            _graphify_command_with_executable(
                GRAPHIFY_BUILD_HELP_COMMAND,
                graphify_executable,
            ),
            lambda output: "ingest" not in output
            and ("folder" in output.lower() or "path" in output.lower()),
        ),
    )
    for step, command, accepts in checks:
        code, output, reason = _run_graphify_runtime_command(
            command,
            command_unavailable_reason="graphify_cli_command_unavailable",
        )
        if reason is not None:
            status_lines.append(f"step={step} status=failed")
            return reason
        if code != 0 or not accepts(output):
            status_lines.append(f"step={step} status=failed")
            return "graphify_cli_contract_unverified"
        status_lines.append(f"step={step} status=done")
    return None


def _write_graphify_synthetic_corpus(corpus_dir: Path) -> None:
    corpus_dir.mkdir(parents=True, exist_ok=True)
    (corpus_dir / "synthetic_module.py").write_text(
        "\n".join(
            (
                "def synthetic_total(values):",
                "    total = 0",
                "    for value in values:",
                "        total += value",
                "    return total",
                "",
            )
        ),
        encoding="utf-8",
    )


def _graphify_ast_smoke_command(
    corpus_dir: Path, output_dir: Path, home_dir: Path, graphify_executable: Path
) -> list[str]:
    return [
        "env",
        "-i",
        f"HOME={home_dir}",
        f"GRAPHIFY_OUT={output_dir}",
        "GRAPHIFY_DISABLE_NETWORK=1",
        "GRAPHIFY_DISABLE_HOOKS=1",
        "GRAPHIFY_DISABLE_SERVICES=1",
        "GRAPHIFY_DISABLE_PRIVATE_INDEXING=1",
        "PYTHONNOUSERSITE=1",
        "NO_COLOR=1",
        str(graphify_executable),
        str(corpus_dir),
    ]


def _run_graphify_smoke_command(command: list[str]) -> tuple[int, str]:
    try:
        result = subprocess.run(
            command,
            cwd=str(ROOT),
            check=False,
            capture_output=True,
            text=True,
            timeout=GRAPHIFY_SMOKE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return 124, ""
    except PermissionError:
        return 126, ""
    except FileNotFoundError:
        return 127, ""
    except (OSError, subprocess.SubprocessError):
        return 125, ""
    return result.returncode, result.stdout + result.stderr


def _graphify_graph_json_counts(path: Path) -> tuple[int, int] | None:
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(parsed, dict):
        return None

    nodes = parsed.get("nodes", parsed.get("node_count"))
    edges = parsed.get("edges", parsed.get("links", parsed.get("edge_count")))
    node_count = len(nodes) if isinstance(nodes, list) else nodes
    edge_count = len(edges) if isinstance(edges, list) else edges
    if isinstance(node_count, int) and isinstance(edge_count, int):
        return node_count, edge_count
    return None


def _run_graphify_ast_smoke(status_lines: list[str], graphify_executable: Path) -> str | None:
    with tempfile.TemporaryDirectory(prefix="skeleton-graphify-smoke-") as tmp:
        tmp_path = Path(tmp)
        corpus_dir = tmp_path / "synthetic-corpus"
        output_dir = tmp_path / "graphify-out"
        home_dir = tmp_path / "home"
        home_dir.mkdir(mode=0o700)
        _write_graphify_synthetic_corpus(corpus_dir)
        command = _graphify_ast_smoke_command(
            corpus_dir,
            output_dir,
            home_dir,
            graphify_executable,
        )
        code, _output = _run_graphify_smoke_command(command)
        if code == 124:
            status_lines.append("step=run_synthetic_ast_smoke status=timeout")
            return "synthetic_ast_smoke_timeout"
        if code == 126:
            status_lines.append("step=run_synthetic_ast_smoke status=failed")
            return GRAPHIFY_COMMAND_PERMISSION_REASON
        if code == 127:
            status_lines.append("step=run_synthetic_ast_smoke status=failed")
            return "graphify_cli_command_unavailable"
        if code == 125:
            status_lines.append("step=run_synthetic_ast_smoke status=failed")
            return GRAPHIFY_COMMAND_LAUNCH_REASON
        if code != 0:
            status_lines.append("step=run_synthetic_ast_smoke status=failed")
            return "synthetic_ast_smoke_failed"
        counts = _graphify_graph_json_counts(corpus_dir / "graphify-out" / "graph.json")
        if counts is None:
            status_lines.append("step=verify_synthetic_graph_json status=failed")
            return "synthetic_graph_json_missing_or_invalid"
        node_count, edge_count = counts
        if node_count <= 0 or edge_count <= 0:
            status_lines.append("step=verify_synthetic_graph_json status=failed")
            return "synthetic_graph_json_empty"
        status_lines.extend(
            (
                "step=run_synthetic_ast_smoke status=done",
                "step=verify_synthetic_graph_json status=done",
                f"synthetic_graph_node_count={node_count}",
                f"synthetic_graph_edge_count={edge_count}",
            )
        )
    return None


def install_graphify_runtime(body: str) -> str:
    task_id = INSTALL_GRAPHIFY_RUNTIME
    approval = _body_field(body, "Operator Approval")
    status_lines = [
        f"uv_version={UV_PINNED_VERSION}",
        f"graphify_version={GRAPHIFY_PINNED_VERSION}",
        f"synthetic_smoke_timeout_seconds={GRAPHIFY_SMOKE_TIMEOUT_SECONDS}",
        f"runtime_command_timeout_seconds={GRAPHIFY_RUNTIME_COMMAND_TIMEOUT_SECONDS}",
        f"python_package_tooling_timeout_seconds={GRAPHIFY_PACKAGE_TOOLING_TIMEOUT_SECONDS}",
        f"user_bootstrap_timeout_seconds={GRAPHIFY_USER_BOOTSTRAP_TIMEOUT_SECONDS}",
        "network_disabled=true",
        "hooks_disabled=true",
        "services_disabled=true",
        "ports_disabled=true",
        "private_indexing_disabled=true",
        "model_credentials_removed_from_smoke=true",
        f"managed_profile_root_count={len(GRAPHIFY_PROFILE_ROOT_RELATIVE_PATHS)}",
        f"managed_version_marker_count={_graphify_existing_version_marker_count()}",
    ]
    if approval != GRAPHIFY_RUNTIME_APPROVAL:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=missing_operator_approval"],
            "not_met",
    )
    status_lines.append("approval_status=verified")

    uv_executable, reason = _graphify_resolve_verified_uv(status_lines)
    if reason is not None or uv_executable is None:
        return _graphify_runtime_blocked_report(
            [*status_lines, "step=select_verified_uv status=failed"],
            reason or GRAPHIFY_UV_VERSION_MISMATCH_REASON,
        )
    status_lines.append("step=select_verified_uv status=done")

    code, _output, reason = _run_graphify_runtime_command(
        _graphify_command_with_executable(GRAPHIFY_TOOL_INSTALL_COMMAND, uv_executable),
        command_unavailable_reason="graphify_tool_command_unavailable",
        cwd=ROOT,
    )
    if reason is not None:
        return _graphify_runtime_blocked_report(
            [*status_lines, "step=install_pinned_graphify_tool status=failed"],
            reason,
        )
    if code != 0:
        return _graphify_runtime_blocked_report(
            [*status_lines, "step=install_pinned_graphify_tool status=failed"],
            "graphify_tool_install_failed",
        )
    status_lines.append("step=install_pinned_graphify_tool status=done")

    try:
        graphify_executable, reason = _graphify_resolve_graphify_cli(
            status_lines,
            uv_executable,
        )
        if reason is not None or graphify_executable is None:
            return _graphify_runtime_blocked_report(
                status_lines,
                reason or "graphify_cli_command_unavailable",
            )
        reason = _graphify_cli_contract_preflight(status_lines, graphify_executable)
        if reason is not None:
            return _graphify_runtime_blocked_report(status_lines, reason)

        backup, backup_status, backup_item_count = _backup_graphify_profiles()
    except Exception:
        return _graphify_runtime_blocked_report(
            status_lines,
            GRAPHIFY_RUNTIME_UNEXPECTED_FAILURE_REASON,
        )
    status_lines.extend(
        (
            f"profile_backup_status={backup_status}",
            f"profile_backup_item_count={backup_item_count}",
            "profile_backup_private=true",
        )
    )
    if backup is None:
        return _graphify_runtime_blocked_report(status_lines, "profile_backup_failed")

    try:
        code, _output, reason = _run_graphify_runtime_command(
            _graphify_command_with_executable(
                GRAPHIFY_CODEX_SKILL_INSTALL_COMMAND,
                graphify_executable,
            ),
            command_unavailable_reason="graphify_cli_command_unavailable",
            cwd=ROOT,
        )
        if reason is not None:
            status_lines.append("step=install_codex_skill status=failed")
            rollback_status = _restore_graphify_profiles_safely(backup)
            return _graphify_runtime_blocked_report(
                status_lines,
                reason,
                rollback_status,
            )
        if code != 0:
            status_lines.append("step=install_codex_skill status=failed")
            rollback_status = _restore_graphify_profiles_safely(backup)
            return _graphify_runtime_blocked_report(
                status_lines,
                "codex_skill_install_failed",
                rollback_status,
            )
        status_lines.append("step=install_codex_skill status=done")

        code, _output, reason = _run_graphify_runtime_command(
            _graphify_command_with_executable(
                GRAPHIFY_HERMES_SKILL_INSTALL_COMMAND,
                graphify_executable,
            ),
            command_unavailable_reason="graphify_cli_command_unavailable",
            cwd=ROOT,
        )
        if reason is not None:
            status_lines.append("step=install_hermes_skill status=failed")
            rollback_status = _restore_graphify_profiles_safely(backup)
            return _graphify_runtime_blocked_report(
                status_lines,
                reason,
                rollback_status,
            )
        if code != 0:
            status_lines.append("step=install_hermes_skill status=failed")
            rollback_status = _restore_graphify_profiles_safely(backup)
            return _graphify_runtime_blocked_report(
                status_lines,
                "hermes_skill_install_failed",
                rollback_status,
            )
        status_lines.append("step=install_hermes_skill status=done")

        reason = _run_graphify_ast_smoke(status_lines, graphify_executable)
        if reason is not None:
            rollback_status = _restore_graphify_profiles_safely(backup)
            return _graphify_runtime_blocked_report(
                status_lines,
                reason,
                rollback_status,
            )
    except Exception:
        rollback_status = _restore_graphify_profiles_safely(backup)
        return _graphify_runtime_blocked_report(
            status_lines,
            GRAPHIFY_RUNTIME_UNEXPECTED_FAILURE_REASON,
            rollback_status,
        )

    status_lines.extend(
        (
            "installed_skill_platform_count=2",
            "synthetic_corpus_status=temporary_cleaned",
            "recovery_snapshot_status=retained",
            "rollback_status=not_needed",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _aufmass_private_registered_paths() -> tuple[Path | None, Path | None, str | None]:
    project = load_runner_project_tree().get("projects", {}).get(
        AUFMASS_PRIVATE_PROJECT_ID
    )
    if not isinstance(project, dict):
        return None, None, "reason=private_project_not_registered"
    if project.get("repo") != AUFMASS_PRIVATE_REGISTERED_REPO:
        return None, None, "reason=private_project_repo_mismatch"
    if project.get("public") is not False:
        return None, None, "reason=private_project_visibility_mismatch"

    checkout_path = Path(str(project.get("checkout_path") or ""))
    workspace_root = Path(str(project.get("worktree_root") or ""))
    for name, path in (
        ("checkout_path", checkout_path),
        ("private_workspace", workspace_root),
    ):
        if not path.is_absolute():
            return None, None, f"reason={name}_not_absolute"
        if any(part == ".." for part in path.parts):
            return None, None, f"reason={name}_traversal"
        if not _path_is_under_allowed_target_base(path):
            return None, None, f"reason={name}_unsafe"

    if _path_is_inside_public_repo_boundary(workspace_root):
        return None, None, "reason=private_workspace_inside_public_repo"
    if _path_is_inside_public_repo_boundary(checkout_path):
        return None, None, "reason=private_checkout_inside_public_repo"

    return checkout_path, workspace_root, None


def _python_import_check_script(modules: tuple[str, ...]) -> str:
    return (
        "import importlib.util, sys\n"
        f"modules={modules!r}\n"
        "missing=[module for module in modules if importlib.util.find_spec(module) is None]\n"
        "sys.exit(1 if missing else 0)\n"
    )


def prepare_aufmass_private_runtime() -> str:
    task_id = PREPARE_AUFMASS_PRIVATE_RUNTIME
    status_lines = [
        f"target_project={AUFMASS_PRIVATE_PROJECT_ID}",
        "private_workspace=registered",
        "report_private_paths=false",
        "report_drawings=false",
        "report_quantities=false",
        "mutation_mode=none",
    ]
    checkout_path, workspace_root, reason = _aufmass_private_registered_paths()
    if reason is not None or checkout_path is None or workspace_root is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, reason or "reason=private_project_unavailable"],
            "not_met",
        )

    pilot_script = ROOT / "scripts" / "aufmass_private_pilot_run.py"
    source_pack_manifest = workspace_root / AUFMASS_PRIVATE_SOURCE_PACK_MANIFEST
    bounded_checks = (
        ("private_checkout", checkout_path.is_dir()),
        ("private_checkout_git", (checkout_path / ".git").exists()),
        ("private_workspace", workspace_root.is_dir()),
        ("source_pack_manifest", source_pack_manifest.is_file()),
        ("pilot_script", pilot_script.is_file()),
        ("tool_python3", shutil.which("python3") is not None),
    )
    for step, ok in bounded_checks:
        status_lines.append(f"step=verify_{step} status={'done' if ok else 'failed'}")
        if not ok:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, f"reason={step}_unavailable"],
                "not_met",
            )

    dependency_checks = (
        ("required_python_modules", AUFMASS_PRIVATE_REQUIRED_MODULES),
        ("dxf_python_module", (AUFMASS_PRIVATE_OPTIONAL_DXF_MODULE,)),
    )
    for step, modules in dependency_checks:
        code, _output = run_command(
            ["python3", "-c", _python_import_check_script(modules)],
            cwd=ROOT,
        )
        status_lines.append(
            f"step=verify_{step} status={'done' if code == 0 else 'failed'}"
        )
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, f"reason={step}_missing"],
                "not_met",
            )

    code, output = run_command(
        [
            "python3",
            "-m",
            "scripts.aufmass_private_pilot_run",
            "--source-pack-manifest",
            str(source_pack_manifest),
            "--branch",
            "manual-only",
        ],
        cwd=ROOT,
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"step=dry_run_private_pilot status=failed exit_code={code}"],
            "not_met",
        )

    try:
        dry_run_summary = json.loads(output or "{}")
    except json.JSONDecodeError:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=parse_dry_run_summary status=failed"],
            "not_met",
        )
    if (
        not isinstance(dry_run_summary, dict)
        or dry_run_summary.get("mode") != "dry-run"
        or dry_run_summary.get("schema")
        != "skeleton.aufmass_private_pilot_public_summary.v1"
    ):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=verify_dry_run_summary status=failed"],
            "not_met",
        )

    status_lines.extend(
        (
            "step=dry_run_private_pilot status=done",
            "step=parse_dry_run_summary status=done",
            "step=verify_dry_run_summary status=done",
            "pilot_mode=dry-run",
            "pilot_summary_schema=skeleton.aufmass_private_pilot_public_summary.v1",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _aufmass_private_metadata(body: str) -> str:
    return (body or "").split("```task", 1)[0]


def _valid_aufmass_private_token(value: str | None) -> bool:
    return (
        isinstance(value, str)
        and _AUFMASS_PRIVATE_TOKEN_RE.fullmatch(value) is not None
    )


def _validate_aufmass_private_issue_metadata(
    task_id: str, body: str, *, include_mode: bool
) -> str | None:
    allowed_fields = {"Mode", "Maintenance Task ID", "Private Source Pack ID", "Run ID"}
    if include_mode:
        allowed_fields.add("Pilot Mode")
    for line in _aufmass_private_metadata(body).splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        field, separator, _value = stripped.partition(":")
        if not separator or field not in allowed_fields:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                ["reason=unsupported_private_aufmass_issue_field"],
                "not_met",
            )
    return None


def _aufmass_private_automation_request(
    task_id: str, body: str, *, include_mode: bool
) -> tuple[AufmassPrivateAutomationRequest | None, str | None]:
    metadata_report = _validate_aufmass_private_issue_metadata(
        task_id, body, include_mode=include_mode
    )
    if metadata_report is not None:
        return None, metadata_report

    metadata = _aufmass_private_metadata(body)
    source_pack_id = _body_field(metadata, "Private Source Pack ID")
    if not _valid_aufmass_private_token(source_pack_id):
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=invalid_private_source_pack_id"],
            "not_met",
        )

    run_id = _body_field(metadata, "Run ID")
    if run_id is not None and not _valid_aufmass_private_token(run_id):
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [f"source_pack_id={source_pack_id}", "reason=invalid_run_id"],
            "not_met",
        )

    mode = "dry-run"
    if include_mode:
        mode = _body_field(metadata, "Pilot Mode") or "dry-run"
        if mode not in {"dry-run", "execute"}:
            return None, _maintenance_report(
                "BLOCKED",
                task_id,
                [f"source_pack_id={source_pack_id}", "reason=invalid_pilot_mode"],
                "not_met",
            )

    return AufmassPrivateAutomationRequest(source_pack_id, mode, run_id), None


def _read_json_file(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, "json_read_failed"
    if not isinstance(data, dict):
        return None, "json_not_object"
    return data, None


def _resolve_private_registry_path(
    workspace_root: Path,
) -> tuple[Path | None, str | None]:
    registry_path = workspace_root / AUFMASS_PRIVATE_AUTOMATION_REGISTRY
    resolved_registry = registry_path.resolve(strict=False)
    if not _path_is_relative_to(resolved_registry, workspace_root):
        return None, "registry_outside_private_workspace"
    if _path_is_inside_public_repo_boundary(resolved_registry):
        return None, "registry_inside_public_repo"
    if not resolved_registry.is_file():
        return None, "registry_missing"
    return resolved_registry, None


def _private_registry_relative_path(
    workspace_root: Path, raw_path: object, label: str
) -> tuple[Path | None, str | None]:
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None, f"{label}_missing"
    if "://" in raw_path or "\\" in raw_path:
        return None, f"{label}_unsafe"
    candidate = Path(raw_path)
    if candidate.is_absolute() or any(part == ".." for part in candidate.parts):
        return None, f"{label}_unsafe"
    resolved = (workspace_root / candidate).resolve(strict=False)
    if not _path_is_relative_to(resolved, workspace_root):
        return None, f"{label}_outside_private_workspace"
    if _path_is_inside_public_repo_boundary(resolved):
        return None, f"{label}_inside_public_repo"
    return resolved, None


def _source_pack_registry_entry(data: dict[str, Any], source_pack_id: str) -> dict[str, Any] | None:
    source_packs = data.get("source_packs")
    if isinstance(source_packs, dict):
        entry = source_packs.get(source_pack_id)
        return entry if isinstance(entry, dict) else None
    return None


def _resolve_aufmass_private_registry_entry(
    task_id: str,
    request: AufmassPrivateAutomationRequest,
    workspace_root: Path,
) -> tuple[AufmassPrivateRegistryEntry | None, str | None]:
    registry_path, reason = _resolve_private_registry_path(workspace_root)
    status_prefix = [f"source_pack_id={request.source_pack_id}"]
    if reason is not None or registry_path is None:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_prefix, f"reason={reason or 'registry_unavailable'}"],
            "not_met",
        )

    registry, reason = _read_json_file(registry_path)
    if reason is not None or registry is None:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_prefix, f"reason=registry_{reason or 'invalid'}"],
            "not_met",
        )
    if registry.get("schema") != AUFMASS_PRIVATE_AUTOMATION_REGISTRY_SCHEMA:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_prefix, "reason=registry_schema_invalid"],
            "not_met",
        )

    entry = _source_pack_registry_entry(registry, request.source_pack_id)
    if entry is None:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_prefix, "reason=source_pack_not_registered"],
            "not_met",
        )

    run_id = request.run_id
    output_root_value: object = entry.get("output_root")
    runs = entry.get("runs")
    if run_id is None:
        latest_run_id = entry.get("latest_run_id")
        if isinstance(latest_run_id, str) and _valid_aufmass_private_token(latest_run_id):
            run_id = latest_run_id
    if run_id is not None and isinstance(runs, dict):
        run_entry = runs.get(run_id)
        if not isinstance(run_entry, dict):
            return None, _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_prefix, f"run_id={run_id}", "reason=run_not_registered"],
                "not_met",
            )
        output_root_value = run_entry.get("output_root", output_root_value)
    if run_id is None:
        run_id = "registry_default"

    manifest_path, reason = _private_registry_relative_path(
        workspace_root, entry.get("source_pack_manifest"), "source_pack_manifest"
    )
    if reason is None and manifest_path is not None and manifest_path.name != AUFMASS_PRIVATE_SOURCE_PACK_MANIFEST:
        reason = "source_pack_manifest_name_invalid"
    artifact_map_path, artifact_reason = _private_registry_relative_path(
        workspace_root, entry.get("artifact_map"), "artifact_map"
    )
    output_root, output_reason = _private_registry_relative_path(
        workspace_root, output_root_value, "output_root"
    )
    reason = reason or artifact_reason or output_reason
    if reason is not None or manifest_path is None or artifact_map_path is None or output_root is None:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_prefix, f"run_id={run_id}", f"reason={reason or 'registry_path_invalid'}"],
            "not_met",
        )
    return (
        AufmassPrivateRegistryEntry(
            source_pack_id=request.source_pack_id,
            manifest_path=manifest_path,
            artifact_map_path=artifact_map_path,
            output_root=output_root,
            run_id=run_id,
        ),
        None,
    )


def _load_and_validate_private_source_pack(
    task_id: str, request: AufmassPrivateAutomationRequest, entry: AufmassPrivateRegistryEntry
) -> tuple[dict[str, Any] | None, str | None]:
    source_pack_data, reason = _read_json_file(entry.manifest_path)
    if reason is not None or source_pack_data is None:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [
                f"source_pack_id={request.source_pack_id}",
                f"run_id={entry.run_id}",
                f"reason=source_pack_{reason or 'invalid'}",
            ],
            "not_met",
        )
    validation = validate_source_pack_manifest(source_pack_data)
    if not validation.ok:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [
                f"source_pack_id={request.source_pack_id}",
                f"run_id={entry.run_id}",
                f"source_pack_warning_count={len(validation.warnings)}",
                f"source_pack_error_count={len(validation.errors)}",
                "reason=source_pack_validation_failed",
            ],
            "not_met",
        )
    return source_pack_data, None


def _source_pack_count(source_pack_data: dict[str, Any], source_type: str | None = None) -> int:
    sources = source_pack_data.get("sources")
    if not isinstance(sources, list):
        return 0
    if source_type is None:
        return len([source for source in sources if isinstance(source, dict)])
    return len(
        [
            source
            for source in sources
            if isinstance(source, dict) and source.get("source_type") == source_type
        ]
    )


def _warning_count(summary: dict[str, Any]) -> int:
    source_validation = summary.get("source_validation")
    if not isinstance(source_validation, dict):
        return 0
    warnings = source_validation.get("warnings")
    return len(warnings) if isinstance(warnings, list) else 0


def _summary_int(summary: dict[str, Any], key: str, default: int = 0) -> int:
    value = summary.get(key)
    return value if isinstance(value, int) and value >= 0 else default


def _artifact_count(summary: dict[str, Any]) -> int:
    value = summary.get("artifact_count")
    if isinstance(value, int) and value >= 0:
        return value
    artifacts = summary.get("private_artifacts")
    return len(artifacts) if isinstance(artifacts, list) else 0


def run_aufmass_private_dxf_review(body: str) -> str:
    task_id = RUN_AUFMASS_PRIVATE_DXF_REVIEW
    request, report = _aufmass_private_automation_request(task_id, body, include_mode=True)
    if report is not None:
        return report
    assert request is not None

    checkout_path, workspace_root, reason = _aufmass_private_registered_paths()
    if reason is not None or checkout_path is None or workspace_root is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"source_pack_id={request.source_pack_id}", reason or "reason=private_project_unavailable"],
            "not_met",
        )

    entry, report = _resolve_aufmass_private_registry_entry(task_id, request, workspace_root)
    if report is not None:
        return report
    assert entry is not None

    source_pack_data, report = _load_and_validate_private_source_pack(task_id, request, entry)
    if report is not None:
        return report
    assert source_pack_data is not None
    validation = validate_source_pack_manifest(source_pack_data)
    dxf_source_count = _source_pack_count(source_pack_data, "dxf")
    selected_source_count = dxf_source_count

    command = [
        "python3",
        "-m",
        "scripts.aufmass_private_pilot_run",
        "--source-pack-manifest",
        str(entry.manifest_path),
        "--branch",
        "dxf-assisted",
    ]
    if request.mode == "execute":
        command.extend(
            [
                "--execute",
                "--private-workspace",
                str(workspace_root),
                "--output-root",
                str(entry.output_root),
                "--artifact-map",
                str(entry.artifact_map_path),
            ]
        )
    code, output = run_command(command, cwd=ROOT)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                f"source_pack_id={request.source_pack_id}",
                f"mode={request.mode}",
                "branch=dxf-assisted",
                f"run_id={entry.run_id}",
                f"warning_count={len(validation.warnings)}",
                f"step=run_private_pilot status=failed exit_code={code}",
            ],
            "not_met",
        )
    try:
        summary = json.loads(output or "{}")
    except json.JSONDecodeError:
        summary = {}
    if (
        not isinstance(summary, dict)
        or summary.get("schema") != "skeleton.aufmass_private_pilot_public_summary.v1"
        or summary.get("mode") != request.mode
        or summary.get("branch") != "dxf-assisted"
    ):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                f"source_pack_id={request.source_pack_id}",
                f"mode={request.mode}",
                "branch=dxf-assisted",
                f"run_id={entry.run_id}",
                "step=verify_public_summary status=failed",
            ],
            "not_met",
        )

    status_lines = [
        "status=done",
        f"source_pack_id={request.source_pack_id}",
        f"mode={request.mode}",
        "branch=dxf-assisted",
        f"selected_source_count={_summary_int(summary, 'selected_source_count', selected_source_count)}",
        f"dxf_source_count={_summary_int(summary, 'dxf_source_count', dxf_source_count)}",
        f"artifact_count={_artifact_count(summary)}",
        f"run_id={entry.run_id}",
        f"warning_count={_warning_count(summary)}",
        f"source_pack_warning_count={len(validation.warnings)}",
    ]
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _review_table_private_paths(output_root: Path) -> list[Path]:
    if not output_root.is_dir():
        return []
    return sorted(output_root.glob("*_room_review_table.json"))


def _summarize_review_table(path: Path) -> tuple[int, dict[str, int], int]:
    data, reason = _read_json_file(path)
    if reason is not None or data is None:
        return 0, {}, 1
    rows = data.get("rows")
    if not isinstance(rows, list):
        return 0, {}, 1
    status_counts: dict[str, int] = {}
    source_tokens: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        status = row.get("review_status")
        if isinstance(status, str) and _valid_aufmass_private_token(status):
            status_counts[status] = status_counts.get(status, 0) + 1
        source_ref = row.get("source_ref")
        if isinstance(source_ref, str) and _valid_aufmass_private_token(source_ref):
            source_tokens.add(source_ref)
    return len(rows), status_counts, len(source_tokens)


def _private_shortlist_artifact_paths(output_root: Path) -> tuple[Path, Path]:
    return (
        output_root / "aufmass_private_shortlist.json",
        output_root / "aufmass_private_shortlist.csv",
    )


def _private_area_schedule_artifact_paths(output_root: Path) -> tuple[Path, Path, Path]:
    return (
        output_root / "aufmass_private_area_schedule.json",
        output_root / "aufmass_private_room_area_schedule.csv",
        output_root / "aufmass_private_wall_area_schedule.csv",
    )


def _private_row_has_text(row: dict[str, Any], keys: tuple[str, ...]) -> bool:
    for key in keys:
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return True
    return False


def _private_row_text(row: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


_PRIVATE_WEAK_STATUS_VALUES = {
    "area_mismatch",
    "candidate",
    "contour",
    "fallback",
    "needs_review",
    "weak",
}
_PRIVATE_STRONG_STATUS_VALUES = {"approved", "strong"}
_PRIVATE_REVIEW_STATUS_KEYS = (
    "row_type",
    "type",
    "category",
    "review_status",
    "filtering_reason",
    "status",
    "match_status",
    "area_status",
    "confidence",
    "confidence_status",
    "source_status",
    "row_status",
    "classification",
    "source_kind",
)
_PRIVATE_ROOM_REF_KEYS = ("room_ref", "room_id", "room_label", "room_name", "room")
_PRIVATE_WALL_REF_KEYS = ("wall_ref", "wall_id", "wall_label", "wall_name", "wall")
_PRIVATE_GENERIC_AREA_KEYS = ("area_m2", "area", "surface_area", "detected_area_m2")


def _private_status_values(row: dict[str, Any]) -> set[str]:
    values: set[str] = set()
    for key in _PRIVATE_REVIEW_STATUS_KEYS:
        value = row.get(key)
        if not isinstance(value, str):
            continue
        normalized = re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")
        if not normalized:
            continue
        values.add(normalized)
        values.update(part for part in normalized.split("_") if part)
    return values


def _private_row_has_weak_status(row: dict[str, Any]) -> bool:
    values = _private_status_values(row)
    return bool(values & _PRIVATE_WEAK_STATUS_VALUES)


def _private_row_has_strong_status(row: dict[str, Any]) -> bool:
    values = _private_status_values(row)
    return bool(values & _PRIVATE_STRONG_STATUS_VALUES)


def _private_row_has_area(row: dict[str, Any]) -> bool:
    for key in ("area_m2", "area", "surface_area", "detected_area_m2"):
        value = row.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            return True
        if isinstance(value, str):
            try:
                if float(value.strip()) > 0:
                    return True
            except ValueError:
                continue
    return False


def _private_positive_float(row: dict[str, Any], keys: tuple[str, ...]) -> tuple[float | None, str | None]:
    for key in keys:
        value = row.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and value > 0:
            return float(value), key
        if isinstance(value, str):
            try:
                parsed = float(value.strip())
            except ValueError:
                continue
            if parsed > 0:
                return parsed, key
    return None, None


def _private_nonnegative_float(
    row: dict[str, Any], keys: tuple[str, ...]
) -> tuple[float | None, str | None]:
    for key in keys:
        value = row.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and value >= 0:
            return float(value), key
        if isinstance(value, str):
            try:
                parsed = float(value.strip())
            except ValueError:
                continue
            if parsed >= 0:
                return parsed, key
    return None, None


def _private_row_is_candidate_contour(row: dict[str, Any]) -> bool:
    return _private_row_has_weak_status(row)


def _private_evidence(
    source: str | None, status: str, confidence: str = "sufficient"
) -> dict[str, str]:
    return {
        "source": source or "missing",
        "status": status,
        "confidence": confidence,
    }


def _private_room_area_schedule_row(
    table_index: int, row_index: int, row: dict[str, Any]
) -> tuple[dict[str, Any] | None, str | None]:
    if _private_row_is_candidate_contour(row):
        return None, "weak_review_status_not_payable_quantity"
    floor_area, floor_source = _private_positive_float(
        row,
        (
            "floor_area_m2",
            "room_floor_area_m2",
            "floor_area",
        ),
    )
    if floor_area is None and _private_row_has_strong_status(row):
        floor_area, floor_source = _private_positive_float(row, _PRIVATE_GENERIC_AREA_KEYS)
    if floor_area is None:
        return None, "missing_floor_area_evidence"
    ceiling_area, ceiling_source = _private_positive_float(
        row, ("ceiling_area_m2", "room_ceiling_area_m2", "ceiling_area")
    )
    ceiling_status = "explicit"
    ceiling_confidence = "sufficient"
    if ceiling_area is None:
        ceiling_area = floor_area
        ceiling_source = floor_source
        ceiling_status = "assumed_equal_to_floor_area"
        ceiling_confidence = "assumed"
    floor_status = "explicit"
    if floor_source in _PRIVATE_GENERIC_AREA_KEYS:
        floor_status = "explicit_generic_area_used_as_floor_area"
    return {
        "table_index": table_index,
        "row_index": row_index,
        "room_ref": _private_row_text(row, _PRIVATE_ROOM_REF_KEYS) or "",
        "floor_area_m2": round(floor_area, 6),
        "ceiling_area_m2": round(ceiling_area, 6),
        "evidence": {
            "floor_area_m2": _private_evidence(floor_source, floor_status),
            "ceiling_area_m2": _private_evidence(
                ceiling_source, ceiling_status, ceiling_confidence
            ),
        },
    }, None


def _private_wall_area_schedule_row(
    table_index: int, row_index: int, row: dict[str, Any]
) -> tuple[dict[str, Any] | None, str | None]:
    if _private_row_is_candidate_contour(row):
        return None, "weak_review_status_not_payable_quantity"
    wall_length, length_source = _private_positive_float(
        row, ("wall_length_m", "length_m", "wall_length", "length")
    )
    height, height_source = _private_positive_float(row, ("height_m", "wall_height_m", "height"))
    opening_area, opening_source = _private_nonnegative_float(
        row, ("opening_area_m2", "openings_area_m2", "opening_area")
    )
    if wall_length is None:
        return None, "missing_wall_length_evidence"
    if height is None:
        return None, "missing_wall_height_evidence"
    opening_status = "explicit"
    opening_confidence = "sufficient"
    if opening_area is None:
        opening_area = 0.0
        opening_source = "missing"
        opening_status = "assumed_zero"
        opening_confidence = "assumed"
    elif opening_area == 0:
        opening_status = "known_zero"
    else:
        opening_status = "known_value"
    gross_wall_area = wall_length * height
    net_wall_area = gross_wall_area - opening_area
    if net_wall_area < 0:
        return None, "opening_area_exceeds_gross_wall_area"
    return {
        "table_index": table_index,
        "row_index": row_index,
        "wall_ref": _private_row_text(row, _PRIVATE_WALL_REF_KEYS) or "",
        "wall_length_m": round(wall_length, 6),
        "height_m": round(height, 6),
        "gross_wall_area_m2": round(gross_wall_area, 6),
        "opening_area_m2": round(opening_area, 6),
        "opening_area_status": opening_status,
        "net_wall_area_m2": round(net_wall_area, 6),
        "evidence": {
            "wall_length_m": _private_evidence(length_source, "explicit"),
            "height_m": _private_evidence(height_source, "explicit"),
            "opening_area_m2": _private_evidence(
                opening_source, opening_status, opening_confidence
            ),
            "gross_wall_area_m2": _private_evidence(
                "wall_length_m,height_m", "calculated_from_explicit_length_and_height"
            ),
            "net_wall_area_m2": _private_evidence(
                "gross_wall_area_m2,opening_area_m2",
                "calculated_from_explicit_gross_and_opening_area",
            ),
        },
    }, None


def _private_shortlist_row(
    table_index: int, row_index: int, row: dict[str, Any]
) -> dict[str, Any]:
    has_room = _private_row_has_text(row, ("room_label", "room_name", "room"))
    has_label = _private_row_has_text(row, ("label", "item_label", "name"))
    has_area = _private_row_has_area(row)
    evidence_score = int(has_room) + int(has_label) + int(has_area)
    reasons = []
    if not has_room:
        reasons.append("missing_room_evidence")
    if not has_label:
        reasons.append("missing_label_evidence")
    if not has_area:
        reasons.append("missing_area_evidence")
    return {
        "table_index": table_index,
        "row_index": row_index,
        "evidence": {
            "has_room": has_room,
            "has_label": has_label,
            "has_area": has_area,
            "score": evidence_score,
        },
        "filtering_reason": "usable_evidence" if evidence_score >= 2 else ",".join(reasons),
        "row": row,
    }


def _read_private_review_rows(
    table_paths: list[Path],
) -> tuple[list[dict[str, Any]], dict[str, int], int]:
    rows: list[dict[str, Any]] = []
    status_counts: dict[str, int] = {}
    warning_count = 0
    for table_index, table_path in enumerate(table_paths):
        data, reason = _read_json_file(table_path)
        if reason is not None or data is None:
            warning_count += 1
            continue
        table_rows = data.get("rows")
        if not isinstance(table_rows, list):
            warning_count += 1
            continue
        for row_index, row in enumerate(table_rows):
            if not isinstance(row, dict):
                warning_count += 1
                continue
            status = row.get("review_status")
            if isinstance(status, str) and _valid_aufmass_private_token(status):
                status_counts[status] = status_counts.get(status, 0) + 1
            rows.append(_private_shortlist_row(table_index, row_index, row))
    return rows, status_counts, warning_count


def _select_private_shortlist_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    max_rows = 100
    preferred = [
        row
        for row in rows
        if isinstance(row.get("evidence"), dict) and row["evidence"].get("score", 0) >= 2
    ]
    if not preferred:
        preferred = sorted(
            rows,
            key=lambda row: (
                row.get("evidence", {}).get("score", 0)
                if isinstance(row.get("evidence"), dict)
                else 0,
                -int(row.get("table_index", 0)),
                -int(row.get("row_index", 0)),
            ),
            reverse=True,
        )[:25]
        for row in preferred:
            row["filtering_reason"] = "fallback_no_rows_with_strong_evidence"
    return preferred[:max_rows]


def _write_private_shortlist_artifacts(
    entry: AufmassPrivateRegistryEntry,
    rows: list[dict[str, Any]],
    input_table_count: int,
    input_row_count: int,
    status_counts: dict[str, int],
    warning_count: int,
) -> str | None:
    resolved_output_root = entry.output_root.resolve(strict=False)
    json_path, csv_path = _private_shortlist_artifact_paths(resolved_output_root)
    for path in (json_path, csv_path):
        resolved = path.resolve(strict=False)
        if not _path_is_relative_to(resolved, resolved_output_root):
            return "shortlist_artifact_path_unsafe"
        if _path_is_inside_public_repo_boundary(resolved):
            return "shortlist_artifact_inside_public_repo"
    payload = {
        "schema": "skeleton.aufmass_private_shortlist.v1",
        "source_pack_id": entry.source_pack_id,
        "run_id": entry.run_id,
        "input_table_count": input_table_count,
        "input_row_count": input_row_count,
        "shortlist_row_count": len(rows),
        "status_counts": status_counts,
        "warning_count": warning_count,
        "rows": rows,
    }
    try:
        entry.output_root.mkdir(parents=True, exist_ok=True)
        json_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(
                csv_file,
                fieldnames=(
                    "table_index",
                    "row_index",
                    "evidence_score",
                    "has_room",
                    "has_label",
                    "has_area",
                    "filtering_reason",
                    "row_json",
                ),
            )
            writer.writeheader()
            for row in rows:
                evidence = row.get("evidence") if isinstance(row.get("evidence"), dict) else {}
                writer.writerow(
                    {
                        "table_index": row.get("table_index"),
                        "row_index": row.get("row_index"),
                        "evidence_score": evidence.get("score", 0),
                        "has_room": str(bool(evidence.get("has_room"))).lower(),
                        "has_label": str(bool(evidence.get("has_label"))).lower(),
                        "has_area": str(bool(evidence.get("has_area"))).lower(),
                        "filtering_reason": row.get("filtering_reason", ""),
                        "row_json": json.dumps(
                            row.get("row", {}), ensure_ascii=False, sort_keys=True
                        ),
                    }
                )
    except OSError:
        return "shortlist_artifact_write_failed"
    return None


def _build_private_area_schedules(
    table_paths: list[Path],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], int]:
    room_rows: list[dict[str, Any]] = []
    wall_rows: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    warning_count = 0
    for table_index, table_path in enumerate(table_paths):
        data, reason = _read_json_file(table_path)
        if reason is not None or data is None:
            warning_count += 1
            diagnostics.append(
                {"table_index": table_index, "row_index": None, "reason": "table_read_failed"}
            )
            continue
        table_rows = data.get("rows")
        if not isinstance(table_rows, list):
            warning_count += 1
            diagnostics.append(
                {"table_index": table_index, "row_index": None, "reason": "table_rows_missing"}
            )
            continue
        for row_index, row in enumerate(table_rows):
            if not isinstance(row, dict):
                warning_count += 1
                diagnostics.append(
                    {
                        "table_index": table_index,
                        "row_index": row_index,
                        "reason": "row_not_object",
                    }
                )
                continue
            room_row, room_reason = _private_room_area_schedule_row(
                table_index, row_index, row
            )
            wall_row, wall_reason = _private_wall_area_schedule_row(
                table_index, row_index, row
            )
            if room_row is not None and wall_row is not None:
                diagnostics.append(
                    {
                        "table_index": table_index,
                        "row_index": row_index,
                        "reason": "ambiguous_room_wall_quantity",
                    }
                )
                continue
            if room_row is not None:
                room_rows.append(room_row)
            if wall_row is not None:
                wall_rows.append(wall_row)
            if room_row is None and wall_row is None:
                diagnostics.append(
                    {
                        "table_index": table_index,
                        "row_index": row_index,
                        "reason": ",".join(
                            sorted(
                                {
                                    reason
                                    for reason in (room_reason, wall_reason)
                                    if reason is not None
                                }
                            )
                        )
                        or "insufficient_area_schedule_evidence",
                    }
                )
    if not table_paths:
        diagnostics.append(
            {"table_index": None, "row_index": None, "reason": "review_table_missing"}
        )
    return room_rows, wall_rows, diagnostics, warning_count


def _write_private_area_schedule_artifacts(
    entry: AufmassPrivateRegistryEntry,
    room_rows: list[dict[str, Any]],
    wall_rows: list[dict[str, Any]],
    diagnostics: list[dict[str, Any]],
    warning_count: int,
) -> str | None:
    resolved_output_root = entry.output_root.resolve(strict=False)
    json_path, room_csv_path, wall_csv_path = _private_area_schedule_artifact_paths(
        resolved_output_root
    )
    for path in (json_path, room_csv_path, wall_csv_path):
        resolved = path.resolve(strict=False)
        if not _path_is_relative_to(resolved, resolved_output_root):
            return "area_schedule_artifact_path_unsafe"
        if _path_is_inside_public_repo_boundary(resolved):
            return "area_schedule_artifact_inside_public_repo"
    payload = {
        "schema": "skeleton.aufmass_private_area_schedule.v1",
        "source_pack_id": entry.source_pack_id,
        "run_id": entry.run_id,
        "room_area_row_count": len(room_rows),
        "wall_area_row_count": len(wall_rows),
        "warning_count": warning_count,
        "diagnostic_count": len(diagnostics),
        "room_area_schedule": room_rows,
        "wall_area_schedule": wall_rows,
        "diagnostics": diagnostics,
    }
    try:
        entry.output_root.mkdir(parents=True, exist_ok=True)
        json_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        with room_csv_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(
                csv_file,
                fieldnames=(
                    "table_index",
                    "row_index",
                    "room_ref",
                    "floor_area_m2",
                    "ceiling_area_m2",
                    "floor_area_status",
                    "ceiling_area_status",
                    "ceiling_area_confidence",
                ),
            )
            writer.writeheader()
            for row in room_rows:
                evidence = row.get("evidence") if isinstance(row.get("evidence"), dict) else {}
                floor = evidence.get("floor_area_m2") if isinstance(evidence, dict) else {}
                ceiling = evidence.get("ceiling_area_m2") if isinstance(evidence, dict) else {}
                writer.writerow(
                    {
                        "table_index": row.get("table_index"),
                        "row_index": row.get("row_index"),
                        "room_ref": row.get("room_ref", ""),
                        "floor_area_m2": row.get("floor_area_m2"),
                        "ceiling_area_m2": row.get("ceiling_area_m2"),
                        "floor_area_status": floor.get("status", "")
                        if isinstance(floor, dict)
                        else "",
                        "ceiling_area_status": ceiling.get("status", "")
                        if isinstance(ceiling, dict)
                        else "",
                        "ceiling_area_confidence": ceiling.get("confidence", "")
                        if isinstance(ceiling, dict)
                        else "",
                    }
                )
        with wall_csv_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(
                csv_file,
                fieldnames=(
                    "table_index",
                    "row_index",
                    "wall_ref",
                    "wall_length_m",
                    "height_m",
                    "gross_wall_area_m2",
                    "opening_area_m2",
                    "opening_area_status",
                    "net_wall_area_m2",
                ),
            )
            writer.writeheader()
            for row in wall_rows:
                writer.writerow(
                    {
                        "table_index": row.get("table_index"),
                        "row_index": row.get("row_index"),
                        "wall_ref": row.get("wall_ref", ""),
                        "wall_length_m": row.get("wall_length_m"),
                        "height_m": row.get("height_m"),
                        "gross_wall_area_m2": row.get("gross_wall_area_m2"),
                        "opening_area_m2": row.get("opening_area_m2"),
                        "opening_area_status": row.get("opening_area_status"),
                        "net_wall_area_m2": row.get("net_wall_area_m2"),
                    }
                )
    except OSError:
        return "area_schedule_artifact_write_failed"
    return None


def build_aufmass_private_area_schedule(body: str) -> str:
    task_id = BUILD_AUFMASS_PRIVATE_AREA_SCHEDULE
    request, report = _aufmass_private_automation_request(task_id, body, include_mode=False)
    if report is not None:
        return report
    assert request is not None

    _checkout_path, workspace_root, reason = _aufmass_private_registered_paths()
    if reason is not None or workspace_root is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                f"source_pack_id={request.source_pack_id}",
                reason or "reason=private_project_unavailable",
            ],
            "not_met",
        )
    entry, report = _resolve_aufmass_private_registry_entry(task_id, request, workspace_root)
    if report is not None:
        return report
    assert entry is not None

    table_paths = _review_table_private_paths(entry.output_root)
    room_rows, wall_rows, diagnostics, warning_count = _build_private_area_schedules(
        table_paths
    )
    reason = _write_private_area_schedule_artifacts(
        entry, room_rows, wall_rows, diagnostics, warning_count
    )
    if reason is not None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                f"source_pack_id={request.source_pack_id}",
                f"run_id={entry.run_id}",
                f"reason={reason}",
            ],
            "not_met",
        )

    status_lines = [
        "status=done",
        f"source_pack_id={request.source_pack_id}",
        f"run_id={entry.run_id}",
        f"room_area_row_count={len(room_rows)}",
        f"wall_area_row_count={len(wall_rows)}",
        f"warning_count={warning_count}",
        f"diagnostic_count={len(diagnostics)}",
    ]
    return _maintenance_report("DONE", task_id, status_lines, "met")


def build_aufmass_private_shortlist(body: str) -> str:
    task_id = BUILD_AUFMASS_PRIVATE_SHORTLIST
    request, report = _aufmass_private_automation_request(task_id, body, include_mode=False)
    if report is not None:
        return report
    assert request is not None

    _checkout_path, workspace_root, reason = _aufmass_private_registered_paths()
    if reason is not None or workspace_root is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"source_pack_id={request.source_pack_id}", reason or "reason=private_project_unavailable"],
            "not_met",
        )
    entry, report = _resolve_aufmass_private_registry_entry(task_id, request, workspace_root)
    if report is not None:
        return report
    assert entry is not None

    table_paths = _review_table_private_paths(entry.output_root)
    rows, status_counts, warning_count = _read_private_review_rows(table_paths)
    shortlist_rows = _select_private_shortlist_rows(rows)
    reason = _write_private_shortlist_artifacts(
        entry,
        shortlist_rows,
        len(table_paths),
        len(rows),
        status_counts,
        warning_count,
    )
    if reason is not None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                f"source_pack_id={request.source_pack_id}",
                f"run_id={entry.run_id}",
                f"reason={reason}",
            ],
            "not_met",
        )

    status_count_lines = [
        f"status_count_{status}={status_counts[status]}"
        for status in sorted(status_counts)
    ]
    status_lines = [
        "status=done",
        f"source_pack_id={request.source_pack_id}",
        f"run_id={entry.run_id}",
        f"input_table_count={len(table_paths)}",
        f"input_row_count={len(rows)}",
        f"shortlist_row_count={len(shortlist_rows)}",
        *status_count_lines,
        f"warning_count={warning_count}",
    ]
    return _maintenance_report("DONE", task_id, status_lines, "met")


def summarize_aufmass_private_review(body: str) -> str:
    task_id = SUMMARIZE_AUFMASS_PRIVATE_REVIEW
    request, report = _aufmass_private_automation_request(task_id, body, include_mode=False)
    if report is not None:
        return report
    assert request is not None

    _checkout_path, workspace_root, reason = _aufmass_private_registered_paths()
    if reason is not None or workspace_root is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"source_pack_id={request.source_pack_id}", reason or "reason=private_project_unavailable"],
            "not_met",
        )
    entry, report = _resolve_aufmass_private_registry_entry(task_id, request, workspace_root)
    if report is not None:
        return report
    assert entry is not None

    table_paths = _review_table_private_paths(entry.output_root)
    row_count = 0
    warning_count = 0
    source_token_count = 0
    status_counts: dict[str, int] = {}
    for table_path in table_paths:
        table_rows, table_status_counts, table_source_tokens = _summarize_review_table(table_path)
        row_count += table_rows
        warning_count += 1 if table_rows == 0 and not table_status_counts else 0
        source_token_count += table_source_tokens
        for status, count in table_status_counts.items():
            status_counts[status] = status_counts.get(status, 0) + count

    status_count_lines = [
        f"status_count_{status}={status_counts[status]}"
        for status in sorted(status_counts)
    ]
    status_lines = [
        "status=done",
        f"source_pack_id={request.source_pack_id}",
        f"run_id={entry.run_id}",
        f"review_table_count={len(table_paths)}",
        f"row_count={row_count}",
        f"source_token_count={source_token_count}",
        f"warning_count={warning_count}",
        *status_count_lines,
    ]
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _non_interactive_sudo(*args: str) -> list[str]:
    return ["sudo", "-n", *args]


def _run_maintenance_command(
    task_id: str,
    step: str,
    command: list[str],
    status_lines: list[str],
    cwd: str | Path | None = None,
) -> str | None:
    code, _output = run_command(command, cwd=cwd)
    if code == 0:
        status_lines.append(f"step={step} status=done")
        return None
    return _maintenance_report(
        "BLOCKED",
        task_id,
        [*status_lines, f"step={step} status=failed exit_code={code}"],
        "not_met",
    )


def _verify_maintenance_command_output(
    task_id: str,
    step: str,
    command: list[str],
    expected_output: str,
    status_lines: list[str],
) -> str | None:
    code, output = run_command(command)
    if code == 0 and output.strip() == expected_output:
        status_lines.append(f"step={step} status=done")
        return None
    return _maintenance_report(
        "BLOCKED",
        task_id,
        [*status_lines, f"step={step} status=failed"],
        "not_met",
    )


def sync_telegram_callback_poller_runtime(workdir: str) -> str:
    task_id = SYNC_TELEGRAM_CALLBACK_POLLER_RUNTIME
    status_lines: list[str] = []
    steps = (
        (
            "stop_callback_timer",
            _non_interactive_sudo("systemctl", "stop", TELEGRAM_CALLBACK_POLLER_TIMER),
            None,
        ),
        (
            "stop_callback_service",
            _non_interactive_sudo(
                "systemctl", "stop", TELEGRAM_CALLBACK_POLLER_SERVICE
            ),
            None,
        ),
        ("fetch_origin_main", ["git", "fetch", "origin", "main"], workdir),
        ("checkout_main", ["git", "checkout", "main"], workdir),
        ("pull_origin_main", ["git", "pull", "--ff-only", "origin", "main"], workdir),
    )
    for step, command, cwd in steps:
        report = _run_maintenance_command(task_id, step, command, status_lines, cwd)
        if report is not None:
            return report

    repository = Path(workdir)
    missing_files = [
        relative_path
        for relative_path in TELEGRAM_CALLBACK_POLLER_RUNTIME_FILES
        if not (repository / relative_path).is_file()
    ]
    if missing_files:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                "step=verify_callback_runtime_files status=failed",
                *[f"missing_file={file_name}" for file_name in missing_files],
            ],
            "not_met",
        )
    status_lines.append("step=verify_callback_runtime_files status=done")

    source_service = repository / "scripts" / TELEGRAM_CALLBACK_POLLER_SERVICE
    source_timer = repository / "scripts" / TELEGRAM_CALLBACK_POLLER_TIMER
    installed_service = f"/etc/systemd/system/{TELEGRAM_CALLBACK_POLLER_SERVICE}"
    installed_timer = f"/etc/systemd/system/{TELEGRAM_CALLBACK_POLLER_TIMER}"
    copy_and_start_steps = (
        (
            "copy_callback_service_unit",
            _non_interactive_sudo("cp", str(source_service), installed_service),
        ),
        (
            "copy_callback_timer_unit",
            _non_interactive_sudo("cp", str(source_timer), installed_timer),
        ),
        (
            "own_callback_service_unit",
            _non_interactive_sudo("chown", "root:root", installed_service),
        ),
        (
            "own_callback_timer_unit",
            _non_interactive_sudo("chown", "root:root", installed_timer),
        ),
        (
            "mode_callback_service_unit",
            _non_interactive_sudo("chmod", "0644", installed_service),
        ),
        (
            "mode_callback_timer_unit",
            _non_interactive_sudo("chmod", "0644", installed_timer),
        ),
        ("systemd_daemon_reload", _non_interactive_sudo("systemctl", "daemon-reload")),
        (
            "enable_callback_timer",
            _non_interactive_sudo("systemctl", "enable", TELEGRAM_CALLBACK_POLLER_TIMER),
        ),
        (
            "start_callback_timer",
            _non_interactive_sudo("systemctl", "start", TELEGRAM_CALLBACK_POLLER_TIMER),
        ),
        (
            "run_callback_service_once",
            _non_interactive_sudo(
                "systemctl", "start", TELEGRAM_CALLBACK_POLLER_SERVICE
            ),
        ),
        (
            "verify_callback_timer_active",
            _non_interactive_sudo(
                "systemctl", "is-active", "--quiet", TELEGRAM_CALLBACK_POLLER_TIMER
            ),
        ),
    )
    for step, command in copy_and_start_steps:
        report = _run_maintenance_command(task_id, step, command, status_lines)
        if report is not None:
            return report

    report = _verify_maintenance_command_output(
        task_id,
        "verify_callback_service_result",
        _non_interactive_sudo(
            "systemctl",
            "show",
            "--property=Result",
            "--value",
            TELEGRAM_CALLBACK_POLLER_SERVICE,
        ),
        "success",
        status_lines,
    )
    if report is not None:
        return report

    return _maintenance_report("DONE", task_id, status_lines, "met")


_ENSURE_CALLBACK_HMAC_SCRIPT = """\
from pathlib import Path
import secrets
import sys

path = Path(sys.argv[1])
name = sys.argv[2]
lines = path.read_text(encoding="utf-8").splitlines()
prefix = f"{name}="
replacement = f"{prefix}{secrets.token_urlsafe(48)}"
for index, line in enumerate(lines):
    if line.startswith(prefix):
        if line[len(prefix):].strip():
            break
        lines[index] = replacement
        path.write_text("\\n".join(lines) + "\\n", encoding="utf-8")
        break
else:
    if lines:
        lines.append(replacement)
    else:
        lines = [replacement]
    path.write_text("\\n".join(lines) + "\\n", encoding="utf-8")
"""

_VERIFY_CALLBACK_HMAC_SCRIPT = """\
from pathlib import Path
import sys

prefix = f"{sys.argv[2]}="
lines = Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
raise SystemExit(
    0 if any(line.startswith(prefix) and line[len(prefix):].strip() for line in lines) else 1
)
"""


def ensure_telegram_callback_local_config() -> str:
    task_id = ENSURE_TELEGRAM_CALLBACK_LOCAL_CONFIG
    status_lines: list[str] = []
    steps = (
        (
            "create_callback_local_config",
            _non_interactive_sudo("touch", TELEGRAM_CALLBACK_LOCAL_CONFIG),
        ),
        (
            "own_callback_local_config",
            _non_interactive_sudo(
                "chown", "root:root", TELEGRAM_CALLBACK_LOCAL_CONFIG
            ),
        ),
        (
            "mode_callback_local_config",
            _non_interactive_sudo("chmod", "0600", TELEGRAM_CALLBACK_LOCAL_CONFIG),
        ),
        (
            "ensure_callback_hmac_secret",
            _non_interactive_sudo(
                "python3",
                "-c",
                _ENSURE_CALLBACK_HMAC_SCRIPT,
                TELEGRAM_CALLBACK_LOCAL_CONFIG,
                TELEGRAM_CALLBACK_HMAC_ENV,
            ),
        ),
        (
            "verify_callback_hmac_secret",
            _non_interactive_sudo(
                "python3",
                "-c",
                _VERIFY_CALLBACK_HMAC_SCRIPT,
                TELEGRAM_CALLBACK_LOCAL_CONFIG,
                TELEGRAM_CALLBACK_HMAC_ENV,
            ),
        ),
    )
    for step, command in steps:
        report = _run_maintenance_command(task_id, step, command, status_lines)
        if report is not None:
            return report
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _target_project_metadata_field(body: str) -> str | None:
    metadata = (body or "").split("```task", 1)[0]
    return _body_field(metadata, "Target Project")


def _project_checkout_path_is_under_runner_base(checkout_path: Path) -> bool:
    try:
        checkout_path.resolve(strict=False).relative_to(RUNNER_PROJECT_CHECKOUT_BASE)
    except ValueError:
        return False
    return True


def _remote_url_matches_project_repo(remote_url: str, repo: str) -> bool:
    remote_url = remote_url.strip()
    expected = repo.strip().removesuffix(".git")
    candidates = {
        expected,
        f"https://github.com/{expected}",
        f"git@github.com:{expected}",
        f"ssh://git@github.com/{expected}",
    }
    return remote_url.removesuffix(".git") in candidates


def _registered_checkout_public_status_lines(
    target_project: str, target_repository: str
) -> list[str]:
    return [
        f"target_project={target_project}",
        f"target_repository={target_repository}",
        "target_project_route=registered_checkout",
    ]


def _registered_project_checkout(
    task_id: str, body: str
) -> tuple[RegisteredProjectCheckout | None, str | None]:
    target_project = _target_project_metadata_field(body)
    if target_project is None:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=missing_target_project"],
            "not_met",
        )

    projects = load_runner_project_tree().get("projects")
    project = projects.get(target_project) if isinstance(projects, dict) else None
    if not isinstance(project, dict):
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [
                f"target_project={target_project}",
                "reason=target_project_unknown",
            ],
            "not_met",
        )

    checkout_path_text = str(project["checkout_path"])
    checkout_path = Path(checkout_path_text)
    repo = str(project["repo"])
    status_lines = _registered_checkout_public_status_lines(
        target_project, repo
    )
    if any(part == ".." for part in checkout_path.parts):
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_path_traversal"],
            "not_met",
        )
    if not _project_checkout_path_is_under_runner_base(checkout_path):
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_path_unsafe"],
            "not_met",
        )
    return RegisteredProjectCheckout(
        target_project=target_project,
        repo=repo,
        checkout_path_text=checkout_path_text,
        checkout_path=checkout_path,
        status_lines=status_lines,
    ), None


def _verify_registered_project_checkout(
    task_id: str, registered_checkout: RegisteredProjectCheckout
) -> str:
    checkout_path = registered_checkout.checkout_path
    status_lines = registered_checkout.status_lines
    if not checkout_path.exists():
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_path_missing"],
            "not_met",
        )
    if not (checkout_path / ".git").exists():
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_git_missing"],
            "not_met",
        )

    command = ["git", "-C", str(checkout_path), "remote", "get-url", "origin"]
    code, output = run_command(command)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_origin_remote status=failed"],
            "not_met",
        )
    if not _remote_url_matches_project_repo(output, registered_checkout.repo):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=verify_origin_remote status=failed"],
            "not_met",
        )

    return _maintenance_report(
        "DONE",
        task_id,
        [
            *status_lines,
            "step=read_origin_remote status=done",
            "step=verify_origin_remote status=done",
        ],
        "met",
    )


def check_project_checkout(body: str) -> str:
    task_id = CHECK_PROJECT_CHECKOUT
    registered_checkout, report = _registered_project_checkout(task_id, body)
    if report is not None:
        return report
    assert registered_checkout is not None
    return _verify_registered_project_checkout(task_id, registered_checkout)


def _registered_skeleton_checkout(
    task_id: str,
) -> tuple[RegisteredProjectCheckout | None, str | None]:
    projects = load_runner_project_tree().get("projects")
    project_items = projects.items() if isinstance(projects, dict) else ()
    skeleton_projects = [
        (project_id, project)
        for project_id, project in project_items
        if isinstance(project, dict) and project.get("repo") == REPO
    ]
    if len(skeleton_projects) != 1:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            ["target_repository=alanua/Skeleton", "reason=skeleton_checkout_unknown"],
            "not_met",
        )

    target_project, project = skeleton_projects[0]
    checkout_path_text = str(project["checkout_path"])
    checkout_path = Path(checkout_path_text)
    repo = str(project["repo"])
    status_lines = _registered_checkout_public_status_lines(target_project, repo)
    if any(part == ".." for part in checkout_path.parts):
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_path_traversal"],
            "not_met",
        )
    if not _project_checkout_path_is_under_runner_base(checkout_path):
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_path_unsafe"],
            "not_met",
        )
    return RegisteredProjectCheckout(
        target_project=target_project,
        repo=repo,
        checkout_path_text=checkout_path_text,
        checkout_path=checkout_path,
        status_lines=status_lines,
    ), None


def _run_freshness_command(
    command: list[str], status_lines: list[str], step: str
) -> tuple[str | None, str | None]:
    code, output = run_command(command)
    if code == 0:
        status_lines.append(f"step={step} status=done")
        return output.strip(), None
    return None, f"step={step} status=failed exit_code={code}"


def _skeleton_expected_head_sha(body: str) -> tuple[str | None, str | None]:
    metadata = (body or "").split("```task", 1)[0]
    expected_head_sha = _body_field(metadata, "Expected Head SHA")
    if expected_head_sha is None:
        return None, None
    if _HEAD_SHA_RE.fullmatch(expected_head_sha) is None:
        return None, "invalid_expected_head_sha"
    return expected_head_sha.lower(), None


def _skeleton_checkout_recovery_root() -> Path:
    configured = os.environ.get("SKELETON_RUNNER_CHECKOUT_RECOVERY_ROOT")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".local" / "state" / "skeleton" / "checkout-recovery"


def _path_has_symlink_component(path: Path) -> bool:
    current = Path(path.anchor) if path.is_absolute() else Path()
    parts = path.parts[1:] if path.is_absolute() else path.parts
    for part in parts:
        current = current / part
        try:
            if current.is_symlink():
                return True
        except OSError:
            return True
    return False


def _ensure_private_skeleton_checkout_recovery_root() -> Path:
    root = _skeleton_checkout_recovery_root()
    if not root.is_absolute():
        raise ValueError("recovery root must be absolute")
    if ".." in root.parts or _path_has_symlink_component(root):
        raise ValueError("recovery root is unsafe")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root_stat = root.stat()
    if not stat.S_ISDIR(root_stat.st_mode):
        raise ValueError("recovery root is not a directory")
    if root_stat.st_uid != os.getuid():
        raise ValueError("recovery root is not owned by the current user")
    if stat.S_IMODE(root_stat.st_mode) != 0o700:
        raise ValueError("recovery root permissions are unsafe")
    return root


def _restore_skeleton_checkout_stash(checkout_path: Path) -> str:
    code, _output = run_command(
        ["git", "-C", str(checkout_path), "stash", "apply", "stash@{0}"]
    )
    if code != 0:
        return "failed"
    code, _output = run_command(
        ["git", "-C", str(checkout_path), "stash", "drop", "stash@{0}"]
    )
    if code != 0:
        return "failed"
    return "restored"


def _create_verified_skeleton_checkout_recovery(
    checkout_path: Path, status_lines: list[str]
) -> tuple[str | None, str | None]:
    code, _output = run_command(
        [
            "git",
            "-C",
            str(checkout_path),
            "stash",
            "push",
            "--include-untracked",
            "-m",
            "skeleton-runner-checkout-recovery",
        ]
    )
    if code != 0:
        return None, "recovery_stash_failed"
    status_lines.append("recovery_stash_status=created")

    code, output = run_command(
        ["git", "-C", str(checkout_path), "rev-parse", "refs/stash"]
    )
    stash_sha = (
        output.strip().splitlines()[0].lower()
        if code == 0 and output.strip()
        else ""
    )
    if code != 0 or _HEAD_SHA_RE.fullmatch(stash_sha) is None:
        restore_status = _restore_skeleton_checkout_stash(checkout_path)
        status_lines.append(f"recovery_restore_status={restore_status}")
        return None, "recovery_stash_sha_invalid"

    try:
        recovery_root = _ensure_private_skeleton_checkout_recovery_root()
    except (OSError, ValueError):
        restore_status = _restore_skeleton_checkout_stash(checkout_path)
        status_lines.append(f"recovery_restore_status={restore_status}")
        return None, "recovery_root_unavailable"

    recovery_ref = f"refs/skeleton-runner/pending-recovery/{stash_sha}"
    code, _output = run_command(
        ["git", "-C", str(checkout_path), "update-ref", recovery_ref, stash_sha]
    )
    if code != 0:
        restore_status = _restore_skeleton_checkout_stash(checkout_path)
        status_lines.append(f"recovery_restore_status={restore_status}")
        return None, "recovery_ref_failed"
    status_lines.append("recovery_ref_status=created")

    bundle_path = recovery_root / f"skeleton-checkout-{stash_sha}.bundle"
    try:
        bundle_path.relative_to(recovery_root)
    except ValueError:
        restore_status = _restore_skeleton_checkout_stash(checkout_path)
        status_lines.append(f"recovery_restore_status={restore_status}")
        return stash_sha, "recovery_artifact_path_unsafe"

    code, _output = run_command(
        [
            "git",
            "-C",
            str(checkout_path),
            "bundle",
            "create",
            str(bundle_path),
            recovery_ref,
        ]
    )
    if code != 0:
        restore_status = _restore_skeleton_checkout_stash(checkout_path)
        status_lines.append(f"recovery_restore_status={restore_status}")
        run_command(["git", "-C", str(checkout_path), "update-ref", "-d", recovery_ref])
        try:
            bundle_path.unlink(missing_ok=True)
        except OSError:
            pass
        return stash_sha, "recovery_artifact_create_failed"

    code, _output = run_command(
        ["git", "-C", str(checkout_path), "bundle", "verify", str(bundle_path)]
    )
    if code != 0:
        restore_status = _restore_skeleton_checkout_stash(checkout_path)
        status_lines.append(f"recovery_restore_status={restore_status}")
        run_command(["git", "-C", str(checkout_path), "update-ref", "-d", recovery_ref])
        try:
            bundle_path.unlink(missing_ok=True)
        except OSError:
            pass
        return stash_sha, "recovery_artifact_verify_failed"

    status_lines.append("recovery_artifact_status=verified")
    return stash_sha, None


def _verify_skeleton_checkout_present(
    task_id: str, registered_checkout: RegisteredProjectCheckout
) -> str | None:
    checkout_path = registered_checkout.checkout_path
    status_lines = registered_checkout.status_lines
    if not checkout_path.exists():
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_path_missing"],
            "not_met",
        )
    if not (checkout_path / ".git").exists():
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_git_missing"],
            "not_met",
        )
    return None


def _read_skeleton_origin(
    task_id: str,
    registered_checkout: RegisteredProjectCheckout,
    status_lines: list[str],
) -> str | None:
    checkout_path = registered_checkout.checkout_path
    origin_url, failure = _run_freshness_command(
        ["git", "-C", str(checkout_path), "remote", "get-url", "origin"],
        status_lines,
        "read_origin_remote",
    )
    if failure is not None or origin_url is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or "reason=origin_read_failed"],
            "not_met",
        )
    if not _remote_url_matches_project_repo(origin_url, registered_checkout.repo):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=verify_origin_remote status=failed"],
            "not_met",
        )
    status_lines.append("step=verify_origin_remote status=done")
    return None


def _read_skeleton_clean_state(
    task_id: str, checkout_path: Path, status_lines: list[str]
) -> str | None:
    status_output, failure = _run_freshness_command(
        ["git", "-C", str(checkout_path), "status", "--porcelain"],
        status_lines,
        "read_worktree_status",
    )
    if failure is not None or status_output is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or "reason=worktree_status_read_failed"],
            "not_met",
        )
    if status_output.strip():
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_dirty"],
            "not_met",
        )
    return None


def _read_skeleton_current_branch(
    task_id: str, checkout_path: Path, status_lines: list[str]
) -> str | None:
    current_branch, failure = _run_freshness_command(
        ["git", "-C", str(checkout_path), "symbolic-ref", "--short", "HEAD"],
        status_lines,
        "read_current_branch",
    )
    if failure is not None or current_branch is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or "step=read_current_branch status=failed", "reason=detached_head"],
            "not_met",
        )
    if current_branch != "main":
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"current_branch={current_branch}", "reason=branch_not_main"],
            "not_met",
        )
    status_lines.append("current_branch=main")
    return None


def _read_recoverable_skeleton_current_branch(
    task_id: str, checkout_path: Path, status_lines: list[str]
) -> tuple[str | None, str | None]:
    current_branch, failure = _run_freshness_command(
        ["git", "-C", str(checkout_path), "symbolic-ref", "--short", "HEAD"],
        status_lines,
        "read_current_branch",
    )
    if failure is not None or current_branch is None:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                failure or "step=read_current_branch status=failed",
                "reason=detached_head",
            ],
            "not_met",
        )
    if current_branch != "main" and _SKELETON_RECOVERABLE_BRANCH_RE.fullmatch(
        current_branch
    ) is None:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"current_branch={current_branch}",
                "reason=branch_not_recoverable",
            ],
            "not_met",
        )
    status_lines.append(f"current_branch={current_branch}")
    return current_branch, None


def _fetch_skeleton_origin_main(
    task_id: str, checkout_path: Path, status_lines: list[str]
) -> str | None:
    _output, failure = _run_freshness_command(
        ["git", "-C", str(checkout_path), "fetch", "--prune", "origin", "main"],
        status_lines,
        "fetch_origin_main",
    )
    if failure is not None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure],
            "not_met",
        )
    return None


def _read_skeleton_sha(
    task_id: str, checkout_path: Path, ref: str, status_lines: list[str], step: str
) -> tuple[str | None, str | None]:
    sha, failure = _run_freshness_command(
        ["git", "-C", str(checkout_path), "rev-parse", ref],
        status_lines,
        step,
    )
    if failure is not None or sha is None or _HEAD_SHA_RE.fullmatch(sha) is None:
        return None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or f"reason={step}_failed"],
            "not_met",
        )
    return sha.lower(), None


def _count_bounded_cli_rows(output: str) -> int:
    return len([line for line in (output or "").splitlines() if line.strip()])


def _classify_skeleton_checkout_sync(
    checkout_path: Path, head_sha: str, github_main_sha: str
) -> tuple[str | None, str | None]:
    if head_sha == github_main_sha:
        return "equal", None

    code, _output = run_command(
        [
            "git",
            "-C",
            str(checkout_path),
            "merge-base",
            "--is-ancestor",
            head_sha,
            github_main_sha,
        ]
    )
    if code == 0:
        return "behind", None
    if code != 1:
        return None, f"step=classify_checkout_behind status=failed exit_code={code}"

    code, _output = run_command(
        [
            "git",
            "-C",
            str(checkout_path),
            "merge-base",
            "--is-ancestor",
            github_main_sha,
            head_sha,
        ]
    )
    if code == 0:
        return "ahead", None
    if code == 1:
        return "diverged", None
    return None, f"step=classify_checkout_ahead status=failed exit_code={code}"


def check_skeleton_freshness() -> str:
    task_id = CHECK_SKELETON_FRESHNESS
    registered_checkout, report = _registered_skeleton_checkout(task_id)
    if report is not None:
        return report
    assert registered_checkout is not None

    checkout_path = registered_checkout.checkout_path
    status_lines = list(registered_checkout.status_lines)
    present_report = _verify_skeleton_checkout_present(task_id, registered_checkout)
    if present_report is not None:
        return present_report

    origin_report = _read_skeleton_origin(task_id, registered_checkout, status_lines)
    if origin_report is not None:
        return origin_report

    clean_report = _read_skeleton_clean_state(task_id, checkout_path, status_lines)
    if clean_report is not None:
        return clean_report

    fetch_report = _fetch_skeleton_origin_main(task_id, checkout_path, status_lines)
    if fetch_report is not None:
        return fetch_report

    head_sha, failure_report = _read_skeleton_sha(
        task_id, checkout_path, "HEAD", status_lines, "read_checkout_head"
    )
    if failure_report is not None or head_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=checkout_head_read_failed"], "not_met"
        )

    origin_main_sha, failure_report = _read_skeleton_sha(
        task_id, checkout_path, "origin/main", status_lines, "read_origin_main"
    )
    if failure_report is not None or origin_main_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=origin_main_read_failed"],
            "not_met",
        )

    github_main_output, failure = _run_freshness_command(
        ["git", "-C", str(checkout_path), "ls-remote", "origin", "refs/heads/main"],
        status_lines,
        "read_github_main",
    )
    github_main_parts = (github_main_output or "").split()
    github_main_sha = github_main_parts[0] if github_main_parts else ""
    if (
        failure is not None
        or _HEAD_SHA_RE.fullmatch(github_main_sha) is None
        or len(github_main_parts) < 2
        or github_main_parts[1] != "refs/heads/main"
    ):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or "reason=github_main_read_failed"],
            "not_met",
        )

    if origin_main_sha != github_main_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=origin_main_not_current_github_main"],
            "not_met",
        )

    sync_state, failure = _classify_skeleton_checkout_sync(
        checkout_path, head_sha, github_main_sha
    )
    if failure is not None or sync_state is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or "reason=unclassified_sync_state"],
            "not_met",
        )
    if sync_state not in {"equal", "ahead", "behind", "diverged"}:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=unclassified_sync_state"],
            "not_met",
        )
    if sync_state in {"behind", "diverged"}:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"checkout_head_sha={head_sha}",
                f"github_main_sha={github_main_sha}",
                f"checkout_sync_state={sync_state}",
                f"reason=checkout_{sync_state}",
            ],
            "not_met",
        )

    open_prs_output, failure = _run_freshness_command(
        ["gh", "pr", "list", "--repo", REPO, "--state", "open"],
        status_lines,
        "query_open_pull_requests",
    )
    if failure is not None or open_prs_output is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or "reason=github_query_failed"],
            "not_met",
        )

    open_issues_output, failure = _run_freshness_command(
        ["gh", "issue", "list", "--repo", REPO, "--state", "open"],
        status_lines,
        "query_open_issues",
    )
    if failure is not None or open_issues_output is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or "reason=github_query_failed"],
            "not_met",
        )

    status_lines.extend(
        (
            f"checkout_head_sha={head_sha}",
            f"github_main_sha={github_main_sha}",
            "github_main_source_of_truth=true",
            f"checkout_sync_state={sync_state}",
            f"open_pull_requests_count={_count_bounded_cli_rows(open_prs_output)}",
            f"open_issues_count={_count_bounded_cli_rows(open_issues_output)}",
            "sourcepack_note=refresh_docs/NOTEBOOKLM_SOURCEPACK.md_when_sourcepack_or_notebooklm_context_changes",
            "review_note=open_prs_and_issues_may_need_rebase_retest_or_scope_review_against_current_main",
            "canon_note=old_chats_and_old_branches_are_not_canon",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def runtime_sync_main(body: str) -> str:
    task_id = RUNTIME_SYNC_MAIN
    expected_head_sha, reason = _skeleton_expected_head_sha(body)
    if reason is not None:
        return _maintenance_report("BLOCKED", task_id, [f"reason={reason}"], "not_met")

    registered_checkout, report = _registered_skeleton_checkout(task_id)
    if report is not None:
        return report
    assert registered_checkout is not None

    checkout_path = registered_checkout.checkout_path
    status_lines = list(registered_checkout.status_lines)
    if expected_head_sha is not None:
        status_lines.append(f"expected_head_sha={expected_head_sha}")

    present_report = _verify_skeleton_checkout_present(task_id, registered_checkout)
    if present_report is not None:
        return present_report

    origin_report = _read_skeleton_origin(task_id, registered_checkout, status_lines)
    if origin_report is not None:
        return origin_report

    branch_report = _read_skeleton_current_branch(task_id, checkout_path, status_lines)
    if branch_report is not None:
        return branch_report

    clean_report = _read_skeleton_clean_state(task_id, checkout_path, status_lines)
    if clean_report is not None:
        return clean_report

    fetch_report = _fetch_skeleton_origin_main(task_id, checkout_path, status_lines)
    if fetch_report is not None:
        return fetch_report

    head_sha, failure_report = _read_skeleton_sha(
        task_id, checkout_path, "HEAD", status_lines, "read_checkout_head"
    )
    if failure_report is not None or head_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=checkout_head_read_failed"], "not_met"
        )

    origin_main_sha, failure_report = _read_skeleton_sha(
        task_id, checkout_path, "origin/main", status_lines, "read_origin_main"
    )
    if failure_report is not None or origin_main_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=origin_main_read_failed"], "not_met"
        )
    if expected_head_sha is not None and origin_main_sha != expected_head_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"github_main_sha={origin_main_sha}",
                "reason=expected_head_sha_mismatch",
            ],
            "not_met",
        )

    sync_state, failure = _classify_skeleton_checkout_sync(
        checkout_path, head_sha, origin_main_sha
    )
    if failure is not None or sync_state is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or "reason=unclassified_sync_state"],
            "not_met",
        )
    if sync_state in {"ahead", "diverged"}:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"checkout_head_sha={head_sha}",
                f"github_main_sha={origin_main_sha}",
                f"checkout_sync_state={sync_state}",
                f"reason=checkout_{sync_state}",
            ],
            "not_met",
        )
    if sync_state == "behind":
        code, _output = run_command(
            ["git", "-C", str(checkout_path), "merge", "--ff-only", "origin/main"]
        )
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, f"step=fast_forward_main status=failed exit_code={code}"],
                "not_met",
            )
        status_lines.append("step=fast_forward_main status=done")
    elif sync_state == "equal":
        status_lines.append("step=fast_forward_main status=not_needed")
    else:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=unclassified_sync_state"],
            "not_met",
        )

    final_head_sha, failure_report = _read_skeleton_sha(
        task_id, checkout_path, "HEAD", status_lines, "read_final_head"
    )
    if failure_report is not None or final_head_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=final_head_read_failed"], "not_met"
        )
    if final_head_sha != origin_main_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"checkout_head_sha={final_head_sha}",
                f"github_main_sha={origin_main_sha}",
                "reason=final_head_mismatch",
            ],
            "not_met",
        )
    if expected_head_sha is not None and final_head_sha != expected_head_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"checkout_head_sha={final_head_sha}",
                "reason=expected_head_sha_mismatch",
            ],
            "not_met",
        )

    status_lines.extend(
        (
            f"checkout_head_sha={final_head_sha}",
            f"github_main_sha={origin_main_sha}",
            "checkout_sync_state=equal",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def recover_skeleton_checkout(body: str) -> str:
    task_id = RECOVER_SKELETON_CHECKOUT
    expected_head_sha, reason = _skeleton_expected_head_sha(body)
    if reason is not None:
        return _maintenance_report("BLOCKED", task_id, [f"reason={reason}"], "not_met")

    registered_checkout, report = _registered_skeleton_checkout(task_id)
    if report is not None:
        return report
    assert registered_checkout is not None

    checkout_path = registered_checkout.checkout_path
    status_lines = list(registered_checkout.status_lines)
    if expected_head_sha is not None:
        status_lines.append(f"expected_head_sha={expected_head_sha}")

    present_report = _verify_skeleton_checkout_present(task_id, registered_checkout)
    if present_report is not None:
        return present_report

    origin_report = _read_skeleton_origin(task_id, registered_checkout, status_lines)
    if origin_report is not None:
        return origin_report

    current_branch, branch_report = _read_recoverable_skeleton_current_branch(
        task_id, checkout_path, status_lines
    )
    if branch_report is not None:
        return branch_report
    assert current_branch is not None

    status_output, failure = _run_freshness_command(
        ["git", "-C", str(checkout_path), "status", "--porcelain"],
        status_lines,
        "read_worktree_status",
    )
    if failure is not None or status_output is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or "reason=worktree_status_read_failed"],
            "not_met",
        )

    fetch_report = _fetch_skeleton_origin_main(task_id, checkout_path, status_lines)
    if fetch_report is not None:
        return fetch_report

    origin_main_sha, failure_report = _read_skeleton_sha(
        task_id, checkout_path, "origin/main", status_lines, "read_origin_main"
    )
    if failure_report is not None or origin_main_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=origin_main_read_failed"], "not_met"
        )
    if expected_head_sha is not None and origin_main_sha != expected_head_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"github_main_sha={origin_main_sha}",
                "reason=expected_head_sha_mismatch",
            ],
            "not_met",
        )

    if status_output.strip():
        _stash_sha, recovery_reason = _create_verified_skeleton_checkout_recovery(
            checkout_path, status_lines
        )
        if recovery_reason is not None:
            return _maintenance_report(
                "NEEDS_OPERATOR",
                task_id,
                [*status_lines, f"reason={recovery_reason}"],
                "not_met",
            )
    else:
        status_lines.append("recovery_stash_status=not_needed")

    if current_branch != "main":
        code, _output = run_command(
            ["git", "-C", str(checkout_path), "checkout", "-B", "main", "origin/main"]
        )
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, f"step=checkout_main status=failed exit_code={code}"],
                "not_met",
            )
        status_lines.append("step=checkout_main status=done")
    else:
        status_lines.append("step=checkout_main status=not_needed")

    code, _output = run_command(
        ["git", "-C", str(checkout_path), "reset", "--hard", "origin/main"]
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"reset_status=failed", f"exit_code={code}"],
            "not_met",
        )
    status_lines.append("reset_status=hard_origin_main")

    code, _output = run_command(["git", "-C", str(checkout_path), "clean", "-fd"])
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"step=clean_untracked status=failed exit_code={code}"],
            "not_met",
        )
    status_lines.append("step=clean_untracked status=done")

    final_status_output, final_status_failure = _run_freshness_command(
        [
            "git",
            "-C",
            str(checkout_path),
            "status",
            "--porcelain",
            "--untracked-files=all",
        ],
        status_lines,
        "read_final_worktree_status",
    )
    if final_status_failure is not None or final_status_output is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                "final_clean_state=false",
                final_status_failure or "reason=final_worktree_status_read_failed",
            ],
            "not_met",
        )
    if final_status_output.strip():
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                "final_clean_state=false",
                "reason=final_checkout_dirty",
            ],
            "not_met",
        )
    status_lines.append("final_clean_state=true")

    final_branch_report = _read_skeleton_current_branch(
        task_id, checkout_path, status_lines
    )
    if final_branch_report is not None:
        return final_branch_report

    final_head_sha, failure_report = _read_skeleton_sha(
        task_id, checkout_path, "HEAD", status_lines, "read_final_head"
    )
    if failure_report is not None or final_head_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=final_head_read_failed"],
            "not_met",
        )
    if final_head_sha != origin_main_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"checkout_head_sha={final_head_sha}",
                f"github_main_sha={origin_main_sha}",
                "reason=final_head_mismatch",
            ],
            "not_met",
        )

    status_lines.extend(
        (
            f"checkout_head_sha={final_head_sha}",
            f"github_main_sha={origin_main_sha}",
            "checkout_sync_state=equal",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def ensure_project_checkout(body: str) -> str:
    task_id = ENSURE_PROJECT_CHECKOUT
    registered_checkout, report = _registered_project_checkout(task_id, body)
    if report is not None:
        return report
    assert registered_checkout is not None

    checkout_path = registered_checkout.checkout_path
    status_lines = registered_checkout.status_lines
    if checkout_path.exists():
        return _verify_registered_project_checkout(task_id, registered_checkout)

    try:
        checkout_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                "step=prepare_checkout_parent status=failed",
                "reason=checkout_parent_prepare_failed",
            ],
            "not_met",
        )
    status_lines.append("step=prepare_checkout_parent status=done")

    clone_url = f"https://github.com/{registered_checkout.repo.removesuffix('.git')}.git"
    code, _output = run_command(["git", "clone", clone_url, str(checkout_path)])
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"step=prepare_checkout status=failed exit_code={code}"],
            "not_met",
        )
    status_lines.append("step=prepare_checkout status=done")
    return _verify_registered_project_checkout(task_id, registered_checkout)


def _pr_branch_validation_metadata(
    body: str,
) -> tuple[PrBranchValidationRequest | None, str | None]:
    metadata = (body or "").split("```task", 1)[0]
    repository, _repository_field = _target_repository_metadata_field(metadata)
    repository = repository or _body_field(metadata, "Repository") or REPO
    pr_number = _body_field(metadata, "Pull Request")
    expected_head_sha = _body_field(metadata, "Expected Head SHA")
    expected_base_sha = _body_field(metadata, "Expected Base SHA")
    profile = _body_field(metadata, "Validation Profile") or "full_pytest"
    policy_receipt = _body_field(metadata, "Validation Policy Receipt")
    allowed_files, allowed_files_reason = _issue_publish_allowed_files(metadata)
    if repository not in ALLOWED_TARGET_REPOSITORIES:
        return None, "unsupported_repository"
    if not isinstance(pr_number, str) or not re.fullmatch(r"[1-9]\d*", pr_number):
        return None, "missing_or_invalid_pull_request"
    if (
        expected_head_sha is not None
        and _HEAD_SHA_RE.fullmatch(expected_head_sha) is None
    ):
        return None, "invalid_expected_head_sha"
    if expected_base_sha is None:
        return None, "missing_expected_base_sha"
    if _HEAD_SHA_RE.fullmatch(expected_base_sha) is None:
        return None, "invalid_expected_base_sha"
    if profile not in PR_BRANCH_VALIDATION_PROFILES:
        return None, "unsupported_validation_profile"
    if policy_receipt is not None and re.fullmatch(r"[0-9a-f]{64}", policy_receipt) is None:
        return None, "invalid_validation_policy_receipt"
    if allowed_files_reason is not None:
        return None, allowed_files_reason
    return (
        PrBranchValidationRequest(
            repository=repository,
            pr_number=int(pr_number),
            expected_head_sha=(
                expected_head_sha.lower()
                if isinstance(expected_head_sha, str)
                else None
            ),
            expected_base_sha=expected_base_sha.lower(),
            profile=profile,
            allowed_files=allowed_files,
            policy_receipt=policy_receipt,
        ),
        None,
    )


def _normalize_pr_branch_validation_state(
    payload: dict[str, Any],
    *,
    expected_repository: str,
    expected_pr_number: int,
    source: str,
) -> dict[str, Any]:
    number = payload.get("number")
    state = payload.get("state")
    base_ref = payload.get("baseRefName")
    base_sha = payload.get("baseRefOid")
    head_ref = payload.get("headRefName")
    head_sha = payload.get("headRefOid")
    if number != expected_pr_number:
        raise RuntimeError(f"{source} PR number mismatch")
    if not isinstance(state, str) or state.upper() not in {"OPEN", "CLOSED", "MERGED"}:
        raise RuntimeError(f"{source} PR state malformed")
    if not isinstance(base_ref, str) or not _safe_target_base_branch_name(base_ref):
        raise RuntimeError(f"{source} base branch malformed")
    if not isinstance(head_ref, str) or not _safe_target_base_branch_name(head_ref):
        raise RuntimeError(f"{source} head branch malformed")
    if not isinstance(base_sha, str) or _HEAD_SHA_RE.fullmatch(base_sha) is None:
        raise RuntimeError(f"{source} base SHA malformed")
    if not isinstance(head_sha, str) or _HEAD_SHA_RE.fullmatch(head_sha) is None:
        raise RuntimeError(f"{source} head SHA malformed")
    if expected_repository not in ALLOWED_TARGET_REPOSITORIES:
        raise RuntimeError(f"{source} repository not allowed")
    return {
        "number": number,
        "state": state.upper(),
        "baseRefName": base_ref,
        "baseRefOid": base_sha.lower(),
        "headRefName": head_ref,
        "headRefOid": head_sha.lower(),
    }


def _pr_branch_validation_rest_state(repository: str, pr_number: int) -> dict[str, Any]:
    if repository not in ALLOWED_TARGET_REPOSITORIES:
        raise RuntimeError("REST PR metadata repository not allowed")
    if not isinstance(pr_number, int) or pr_number <= 0:
        raise RuntimeError("REST PR metadata number malformed")
    code, output = run_command(
        [
            "gh",
            "api",
            "--method",
            "GET",
            f"repos/{repository}/pulls/{pr_number}",
        ]
    )
    if code != 0:
        raise RuntimeError("REST PR metadata read failed")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("REST PR metadata returned non-object JSON")
    base = parsed.get("base")
    head = parsed.get("head")
    if not isinstance(base, dict) or not isinstance(head, dict):
        raise RuntimeError("REST PR metadata refs malformed")
    state = parsed.get("state")
    if state == "closed" and parsed.get("merged") is True:
        normalized_state = "MERGED"
    elif isinstance(state, str):
        normalized_state = state.upper()
    else:
        normalized_state = state
    return _normalize_pr_branch_validation_state(
        {
            "number": parsed.get("number"),
            "state": normalized_state,
            "baseRefName": base.get("ref"),
            "baseRefOid": base.get("sha"),
            "headRefName": head.get("ref"),
            "headRefOid": head.get("sha"),
        },
        expected_repository=repository,
        expected_pr_number=pr_number,
        source="REST PR metadata",
    )


def _get_pr_branch_validation_state(
    repository: str, pr_number: int
) -> tuple[dict[str, Any], str]:
    code, output = run_command(
        [
            "gh",
            "pr",
            "view",
            str(pr_number),
            "--repo",
            repository,
            "--json",
            "number,state,baseRefName,baseRefOid,headRefName,headRefOid",
        ]
    )
    try:
        if code != 0:
            raise RuntimeError("gh pr view failed")
        parsed = json.loads(output or "{}")
        if not isinstance(parsed, dict):
            raise RuntimeError("gh pr view returned non-object JSON")
        return (
            _normalize_pr_branch_validation_state(
                parsed,
                expected_repository=repository,
                expected_pr_number=pr_number,
                source="gh pr view",
            ),
            "gh",
        )
    except (RuntimeError, json.JSONDecodeError):
        try:
            return _pr_branch_validation_rest_state(repository, pr_number), "rest"
        except (RuntimeError, json.JSONDecodeError) as exc:
            raise RuntimeError("PR metadata unavailable") from exc


def _produced_pr_url_from_report(report: str) -> str | None:
    pr_url = extract_pr_url(report)
    if pr_url is not None and _PUBLIC_GITHUB_PR_URL_RE.fullmatch(pr_url) is not None:
        return pr_url
    for key in ("draft_pr_url", "existing_pr_url", "pr_url"):
        match = re.search(
            rf"^\s*{re.escape(key)}=(?P<url>\S+)\s*$",
            report or "",
            re.MULTILINE,
        )
        if match is not None:
            value = match.group("url")
            if _PUBLIC_GITHUB_PR_URL_RE.fullmatch(value) is not None:
                return value
    return None


def _declared_existing_pr_number(body: str) -> int | None:
    task_fields = _shadow_task_block_mapping(body)
    candidates: list[object] = []
    for key in (
        "update_existing_pr",
        "existing_pr",
        "existing_pr_url",
        "pr_url",
        "pull_request",
        "pull_request_number",
    ):
        if key in task_fields:
            candidates.append(task_fields[key])
    metadata = _metadata_before_task(body)
    for field in (
        "Update Existing PR",
        "Existing PR",
        "Existing PR URL",
        "Pull Request",
    ):
        value = _body_field(metadata, field)
        if value is not None:
            candidates.append(value)
    for candidate in candidates:
        if isinstance(candidate, bool) or candidate is None:
            continue
        if isinstance(candidate, int):
            if candidate > 0:
                return candidate
            continue
        if isinstance(candidate, str):
            stripped = candidate.strip()
            if re.fullmatch(r"[1-9]\d*", stripped):
                return int(stripped)
            number = extract_pr_number(stripped)
            if number is not None:
                return number
    return None


def _declared_existing_pr_expected_head_sha(body: str) -> str | None:
    task_fields = _shadow_task_block_mapping(body)
    candidates: list[object] = []
    for key in (
        "expected_existing_pr_head_sha",
        "expected_pr_head_sha",
        "expected_head_sha",
        "head_sha",
    ):
        if key in task_fields:
            candidates.append(task_fields[key])
    metadata = _metadata_before_task(body)
    for field in (
        "Expected Existing PR Head SHA",
        "Expected PR Head SHA",
        "Expected Head SHA",
        "Head SHA",
    ):
        value = _body_field(metadata, field)
        if value is not None:
            candidates.append(value)
    for candidate in candidates:
        if isinstance(candidate, str) and _HEAD_SHA_RE.fullmatch(candidate.strip()):
            return candidate.strip().lower()
    return None


def _declared_existing_pr_expected_head_branch(body: str) -> str | None:
    task_fields = _shadow_task_block_mapping(body)
    candidates: list[object] = []
    for key in (
        "expected_existing_pr_head_branch",
        "expected_pr_head_branch",
        "expected_head_branch",
        "head_branch",
    ):
        if key in task_fields:
            candidates.append(task_fields[key])
    metadata = _metadata_before_task(body)
    for field in ("Expected PR Head Branch", "Expected Head Branch", "Head Branch"):
        value = _body_field(metadata, field)
        if value is not None:
            candidates.append(value)
    for candidate in candidates:
        if isinstance(candidate, str) and _safe_issue_publish_branch_name(candidate.strip()):
            return candidate.strip()
    return None


def _codegen_existing_pr_worktree_request(
    body: str,
) -> tuple[CodegenExistingPrWorktreeRequest | None, str | None]:
    pr_number = _declared_existing_pr_number(body)
    if pr_number is None:
        if _codegen_publication_contract_requires_existing_pr(body):
            return None, "missing_existing_pr_number"
        return None, None
    expected_head_sha = _declared_existing_pr_expected_head_sha(body)
    if expected_head_sha is None:
        return None, "missing_expected_pr_head_sha"
    return (
        CodegenExistingPrWorktreeRequest(
            pr_number=pr_number,
            expected_head_sha=expected_head_sha,
            expected_head_branch=_declared_existing_pr_expected_head_branch(body),
        ),
        None,
    )


def _codegen_publication_contract_requires_existing_pr(body: str) -> bool:
    task_fields = _shadow_task_block_mapping(body)
    for key in ("update_existing_pr", "existing_pr"):
        value = task_fields.get(key)
        if value is True:
            return True
        if isinstance(value, str) and value.strip().lower() in {"true", "yes", "1"}:
            return True
    metadata = _metadata_before_task(body)
    for field in ("Update Existing PR", "Existing PR"):
        value = _body_field(metadata, field)
        if isinstance(value, str) and value.strip().lower() in {"true", "yes", "1"}:
            return True
    return False


def _continuation_issue_idempotency_key(
    repository: str, pr_number: int, head_sha: str, base_sha: str
) -> str:
    payload = f"{repository}|{pr_number}|{head_sha}|{base_sha}".encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()[:24]
    return f"validate-pr-branch:{repository}:pr-{pr_number}:{digest}"


def _validate_pr_branch_continuation_body(
    *,
    repository: str,
    pr_number: int,
    head_sha: str,
    base_sha: str,
    source_issue: int,
    source_repository: str,
    allowed_files: tuple[str, ...],
    validation_policy: ValidationPolicy,
    idempotency_key: str,
) -> str:
    return "\n".join(
        (
            "schema: skeleton.runner_task.v1",
            "privacy_boundary: PUBLIC_SAFE_QUEUE_AND_PR_METADATA_ONLY",
            f"idempotency_key: {idempotency_key}",
            "allowed_files:",
            *(f"  - {path}" for path in allowed_files),
            "",
            f"Mode: {RUNTIME_MAINTENANCE_MODE}",
            f"Maintenance Task ID: {VALIDATE_PR_BRANCH}",
            f"Repository: {repository}",
            f"Pull Request: {pr_number}",
            f"Expected Head SHA: {head_sha}",
            f"Expected Base SHA: {base_sha}",
            f"Validation Profile: {validation_policy.profile}",
            f"Validation Policy Receipt: {validation_policy.receipt}",
            f"Source Repository: {source_repository}",
            f"Source Issue: {source_issue}",
            "",
            "```task",
            "Validate the exact produced PR branch through the Runner validation route.",
            "```",
        )
    )


def _find_existing_validation_continuation_issue(
    idempotency_key: str,
) -> int | None:
    code, output = run_command(
        [
            "gh",
            "issue",
            "list",
            "--repo",
            REPO,
            "--label",
            LABEL_AGENT_TASK,
            "--state",
            "open",
            "--search",
            idempotency_key,
            "--json",
            "number,body,labels",
            "--limit",
            "20",
        ]
    )
    if code != 0:
        raise RuntimeError("validation continuation lookup failed")
    parsed = json.loads(output or "[]")
    if not isinstance(parsed, list):
        raise RuntimeError("validation continuation lookup returned non-list JSON")
    matches: list[int] = []
    for issue in parsed:
        if not isinstance(issue, dict):
            continue
        if idempotency_key not in str(issue.get("body") or ""):
            continue
        labels = _issue_label_names(issue)
        if LABEL_AGENT_TASK not in labels:
            continue
        number = _queue_replenisher_issue_number(issue)
        if number is not None:
            matches.append(number)
    if len(matches) > 1:
        raise RuntimeError("duplicate validation continuation issues")
    return matches[0] if matches else None


def _create_validation_continuation_issue(
    *,
    title: str,
    body: str,
) -> int | None:
    code, output = run_command(
        [
            "gh",
            "issue",
            "create",
            "--repo",
            REPO,
            "--title",
            title,
            "--body",
            body,
            "--label",
            LABEL_AGENT_TASK,
            "--label",
            LABEL_RUN_NOW,
            "--label",
            LABEL_READY,
        ]
    )
    if code != 0:
        raise RuntimeError("validation continuation issue create failed")
    created_url = output.strip()
    match = re.search(r"/issues/(?P<number>[1-9]\d*)(?:/|$)", created_url)
    return int(match.group("number")) if match is not None else None


def _get_pr_branch_validation_file_paths(
    repository: str, pr_number: int
) -> tuple[str, ...]:
    if repository not in ALLOWED_TARGET_REPOSITORIES:
        raise RuntimeError("PR file metadata repository not allowed")
    if not isinstance(pr_number, int) or pr_number <= 0:
        raise RuntimeError("PR file metadata number malformed")
    files: list[str] = []
    seen: set[str] = set()
    max_pages = 30
    for page in range(1, max_pages + 1):
        code, output = run_command(
            [
                "gh",
                "api",
                "--method",
                "GET",
                f"repos/{repository}/pulls/{pr_number}/files",
                "-f",
                "per_page=100",
                "-f",
                f"page={page}",
            ]
        )
        if code != 0:
            raise RuntimeError("PR file metadata read failed")
        parsed = json.loads(output or "[]")
        if not isinstance(parsed, list):
            raise RuntimeError("PR file metadata returned non-list JSON")
        for file_info in parsed:
            if not isinstance(file_info, dict):
                raise RuntimeError("produced_pr_changed_files_malformed")
            path = file_info.get("filename")
            if not isinstance(path, str):
                path = file_info.get("path")
            if not isinstance(path, str) or not path:
                raise RuntimeError("produced_pr_changed_files_malformed")
            if not _safe_issue_publish_file_path(path):
                raise RuntimeError("produced_pr_changed_files_unsafe")
            if path in seen:
                raise RuntimeError("produced_pr_changed_files_duplicate")
            seen.add(path)
            files.append(path)
        if len(parsed) < 100:
            break
    else:
        raise RuntimeError("PR file metadata pagination incomplete")
    if not files:
        raise RuntimeError("produced_pr_changed_files_missing")
    return tuple(sorted(files))


def _pr_branch_validation_binding(
    pr_state: dict[str, Any],
) -> tuple[str, str, str, str, str]:
    return (
        str(pr_state.get("state") or ""),
        str(pr_state.get("baseRefName") or ""),
        str(pr_state.get("baseRefOid") or "").lower(),
        str(pr_state.get("headRefName") or ""),
        str(pr_state.get("headRefOid") or "").lower(),
    )


def ensure_codegen_pr_validation_continuation(
    *,
    source_issue: int,
    issue_body: str,
    report: str,
) -> ProducedPrValidationContinuation | None:
    if runner_report_status(report) != "DONE":
        return None
    pr_url = _produced_pr_url_from_report(report)
    if pr_url is None:
        return None
    pr_number = extract_pr_number(pr_url)
    if pr_number is None:
        return None
    repository = extract_pr_repository(pr_url)
    if repository not in ALLOWED_TARGET_REPOSITORIES:
        raise RuntimeError("produced_pr_repository_not_allowed")
    declared_pr = _declared_existing_pr_number(issue_body)
    if declared_pr is not None and declared_pr != pr_number:
        raise RuntimeError("publication_contract_existing_pr_mismatch")
    if declared_pr is None and _codegen_publication_contract_requires_existing_pr(issue_body):
        raise RuntimeError("publication_contract_existing_pr_unverifiable")

    pr_state, _source = _get_pr_branch_validation_state(repository, pr_number)
    if pr_state.get("state") != "OPEN":
        raise RuntimeError("produced_pr_not_open")
    head_sha = str(pr_state.get("headRefOid") or "").lower()
    base_sha = str(pr_state.get("baseRefOid") or "").lower()
    base_ref = str(pr_state.get("baseRefName") or "")
    head_ref = str(pr_state.get("headRefName") or "")
    if _HEAD_SHA_RE.fullmatch(head_sha) is None:
        raise RuntimeError("produced_pr_head_sha_invalid")
    if _HEAD_SHA_RE.fullmatch(base_sha) is None:
        raise RuntimeError("produced_pr_base_sha_invalid")
    report_commit, _files = extract_runner_report_pr_binding(report)
    if report_commit is not None and report_commit.lower() != head_sha:
        raise RuntimeError("produced_pr_head_sha_mismatch")
    if declared_pr is not None and declared_pr == pr_number:
        declared_head = _body_field(_metadata_before_task(issue_body), "Expected Head SHA")
        if (
            isinstance(declared_head, str)
            and _HEAD_SHA_RE.fullmatch(declared_head) is not None
            and declared_head.lower() != head_sha
        ):
            raise RuntimeError("declared_existing_pr_head_stale")
    pr_binding = _pr_branch_validation_binding(pr_state)
    changed_files = _get_pr_branch_validation_file_paths(repository, pr_number)
    reread_pr_state, _reread_source = _get_pr_branch_validation_state(
        repository, pr_number
    )
    if _pr_branch_validation_binding(reread_pr_state) != pr_binding:
        raise RuntimeError("produced_pr_state_drifted")

    validation_policy = _validation_policy(
        repository=repository,
        head_sha=head_sha,
        base_sha=base_sha,
        changed_files=changed_files,
    )

    idempotency_key = _continuation_issue_idempotency_key(
        repository, pr_number, head_sha, base_sha
    )
    existing_issue = _find_existing_validation_continuation_issue(idempotency_key)
    if existing_issue is not None:
        return ProducedPrValidationContinuation(
            repository=repository,
            pr_number=pr_number,
            pr_url=pr_url,
            head_sha=head_sha,
            base_sha=base_sha,
            base_ref=base_ref,
            head_ref=head_ref,
            idempotency_key=idempotency_key,
            created=False,
            issue_number=existing_issue,
        )

    body = _validate_pr_branch_continuation_body(
        repository=repository,
        pr_number=pr_number,
        head_sha=head_sha,
        base_sha=base_sha,
        source_issue=source_issue,
        source_repository=_current_queue_repository(),
        allowed_files=changed_files,
        validation_policy=validation_policy,
        idempotency_key=idempotency_key,
    )
    issue_number = _create_validation_continuation_issue(
        title=f"Validate PR #{pr_number} at {head_sha[:8]}",
        body=body,
    )
    return ProducedPrValidationContinuation(
        repository=repository,
        pr_number=pr_number,
        pr_url=pr_url,
        head_sha=head_sha,
        base_sha=base_sha,
        base_ref=base_ref,
        head_ref=head_ref,
        idempotency_key=idempotency_key,
        created=True,
        issue_number=issue_number,
    )


def _preflight_pr_refresh_metadata(
    body: str,
) -> tuple[PreflightPrRefreshRequest | None, str | None]:
    metadata = (body or "").split("```task", 1)[0]
    pr_number = _body_field(metadata, "Pull Request")
    expected_head_sha = _body_field(metadata, "Expected Head SHA")
    if not isinstance(pr_number, str) or not re.fullmatch(r"[1-9]\d*", pr_number):
        return None, "missing_or_invalid_pull_request"
    if (
        expected_head_sha is not None
        and _HEAD_SHA_RE.fullmatch(expected_head_sha) is None
    ):
        return None, "invalid_expected_head_sha"
    return (
        PreflightPrRefreshRequest(
            pr_number=int(pr_number),
            expected_head_sha=(
                expected_head_sha.lower()
                if isinstance(expected_head_sha, str)
                else None
            ),
        ),
        None,
    )


def _get_preflight_pr_refresh_state(pr_number: int) -> dict[str, Any]:
    code, output = run_command(
        [
            "gh",
            "pr",
            "view",
            str(pr_number),
            "--repo",
            REPO,
            "--json",
            (
                "number,state,baseRefName,headRefName,headRefOid,"
                "headRepository,headRepositoryOwner,files"
            ),
        ]
    )
    if code != 0:
        raise RuntimeError("gh pr view failed")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("gh pr view returned non-object JSON")
    return parsed


def _get_preflight_compare_state(head_sha: str) -> dict[str, Any]:
    code, output = run_command(
        ["gh", "api", f"repos/{REPO}/compare/main...{head_sha}"]
    )
    if code != 0:
        raise RuntimeError("gh compare failed")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("gh compare returned non-object JSON")
    return parsed


def _main_contains_path(path: str) -> bool:
    code, _output = run_command(
        [
            "gh",
            "api",
            "--method",
            "GET",
            f"repos/{REPO}/contents/{urllib.parse.quote(path, safe='/')}",
            "-f",
            "ref=main",
        ]
    )
    return code == 0


def _pr_file_paths(pr_state: dict[str, Any]) -> list[str]:
    files = pr_state.get("files")
    if not isinstance(files, list):
        return []
    paths: list[str] = []
    for file_info in files:
        if isinstance(file_info, dict) and isinstance(file_info.get("path"), str):
            paths.append(file_info["path"])
        elif isinstance(file_info, dict) and isinstance(file_info.get("filename"), str):
            paths.append(file_info["filename"])
    return paths


def _repository_name_with_owner(repository: object) -> str | None:
    if isinstance(repository, dict):
        name = repository.get("nameWithOwner")
        if isinstance(name, str):
            return name
        owner = repository.get("owner")
        repo_name = repository.get("name")
        if isinstance(owner, dict):
            owner = owner.get("login")
        if isinstance(owner, str) and isinstance(repo_name, str):
            return f"{owner}/{repo_name}"
    return None


def _head_repository_name_with_owner(pr_state: dict[str, Any]) -> str | None:
    repository = pr_state.get("headRepository")
    if not isinstance(repository, dict):
        return None
    repo = _repository_name_with_owner(repository)
    owner = pr_state.get("headRepositoryOwner")
    if isinstance(owner, dict):
        owner = owner.get("login")
    # gh 2.45 returns {name, id} and a separate owner {login, id}.
    # Node IDs and the runner's repository cannot supply a missing name.
    if repo is None:
        name = repository.get("name")
        if "nameWithOwner" in repository or not isinstance(name, str) or not name:
            return None
        if not isinstance(owner, str) or not owner or "/" in owner or "/" in name:
            return None
        repo = f"{owner}/{name}"
    parts = repo.split("/")
    if len(parts) != 2 or not all(parts):
        return None
    if "headRepositoryOwner" in pr_state and owner != parts[0]:
        return None
    if "name" in repository and repository["name"] != parts[1]:
        return None
    if "owner" in repository:
        nested_owner = repository["owner"]
        if isinstance(nested_owner, dict):
            nested_owner = nested_owner.get("login")
        if nested_owner != parts[0]:
            return None
    return repo


def _preflight_refresh_next_action(
    *,
    pr_state: dict[str, Any],
    compare_state: dict[str, Any] | None,
    changed_files: list[str],
    files_on_main: list[str],
) -> str:
    if str(pr_state.get("state") or "").upper() != "OPEN":
        if compare_state is not None and int(compare_state.get("ahead_by") or 0) == 0:
            return "mark_obsolete"
        return "manual_review_required"
    if pr_state.get("baseRefName") != "main":
        return "manual_review_required"
    if (
        not pr_state.get("headRefName")
        or _head_repository_name_with_owner(pr_state) != REPO
    ):
        return "manual_review_required"
    if compare_state is None:
        return "manual_review_required"

    ahead_by = int(compare_state.get("ahead_by") or 0)
    behind_by = int(compare_state.get("behind_by") or 0)
    compare_status = str(compare_state.get("status") or "")
    if ahead_by == 0 or compare_status == "identical":
        return "mark_obsolete"
    if files_on_main:
        return "manual_review_required"
    if changed_files and behind_by > 0:
        return "create_fresh_pr"
    return "validate_and_merge"


def preflight_pr_refresh(body: str) -> str:
    task_id = PREFLIGHT_PR_REFRESH
    request, reason = _preflight_pr_refresh_metadata(body)
    if reason is not None:
        return _maintenance_report("BLOCKED", task_id, [f"reason={reason}"], "not_met")
    assert request is not None

    status_lines = [
        f"repository={REPO}",
        f"pull_request={request.pr_number}",
    ]
    try:
        pr_state = _get_preflight_pr_refresh_state(request.pr_number)
    except Exception:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_pr_metadata status=failed"],
            "not_met",
        )
    status_lines.append("step=read_pr_metadata status=done")

    if pr_state.get("number") != request.pr_number:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=pr_number_mismatch"],
            "not_met",
        )

    head_sha = str(pr_state.get("headRefOid") or "").lower()
    if _HEAD_SHA_RE.fullmatch(head_sha) is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=pr_head_sha_invalid"],
            "not_met",
        )
    if request.expected_head_sha is not None and head_sha != request.expected_head_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=expected_head_sha_mismatch"],
            "not_met",
        )
    status_lines.append(f"head_sha={head_sha}")

    changed_files = _pr_file_paths(pr_state)
    status_lines.append(f"changed_files_count={len(changed_files)}")
    status_lines.extend(f"changed_file={path}" for path in changed_files)

    compare_state: dict[str, Any] | None = None
    try:
        compare_state = _get_preflight_compare_state(head_sha)
    except Exception:
        status_lines.append("step=compare_main_to_head status=failed")
    else:
        status_lines.extend(
            (
                "step=compare_main_to_head status=done",
                f"compare_status={compare_state.get('status')}",
                f"compare_ahead_by={int(compare_state.get('ahead_by') or 0)}",
                f"compare_behind_by={int(compare_state.get('behind_by') or 0)}",
            )
        )

    files_on_main = [path for path in changed_files if _main_contains_path(path)]
    status_lines.append(f"files_on_main_count={len(files_on_main)}")
    status_lines.extend(f"file_on_main={path}" for path in files_on_main)

    next_action = _preflight_refresh_next_action(
        pr_state=pr_state,
        compare_state=compare_state,
        changed_files=changed_files,
        files_on_main=files_on_main,
    )
    status_lines.extend(
        (
            f"pr_state={str(pr_state.get('state') or '').upper()}",
            f"base_ref={pr_state.get('baseRefName')}",
            f"head_ref={pr_state.get('headRefName') or ''}",
            f"head_repository={_head_repository_name_with_owner(pr_state) or ''}",
            f"next_action={next_action}",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _validation_worktree_path(repository: str, pr_number: int) -> Path:
    return (
        target_repository_worktree_root(repository)
        / PR_BRANCH_VALIDATION_WORKTREE_DIR
        / f"pr-{pr_number}"
    )


def _ensure_safe_validation_worktree_path(repository: str, path: str | Path) -> Path:
    root = target_repository_worktree_root(repository).resolve(strict=False)
    candidate = Path(path).expanduser().resolve(strict=False)
    if candidate == root:
        raise ValueError("validation worktree cannot be the worktree root")
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("validation worktree is outside runner worktree root") from exc
    return candidate


def _pr_branch_validation_checkout_path(
    repository: str,
) -> tuple[Path | None, str | None]:
    if repository == REPO:
        return ROOT, None
    checkout_block_reason = verify_target_repository_checkout(repository)
    if checkout_block_reason is not None:
        return None, "target_repository_checkout_unavailable"
    return target_repository_checkout_path(repository), None


def _pr_branch_validation_block_reason(
    request: PrBranchValidationRequest, pr_state: dict[str, Any]
) -> str | None:
    if pr_state.get("number") != request.pr_number:
        return "pr_number_mismatch"
    if str(pr_state.get("state") or "").upper() != "OPEN":
        return "pr_not_open"
    base_ref = pr_state.get("baseRefName")
    if not isinstance(base_ref, str) or not _safe_target_base_branch_name(base_ref):
        return "pr_base_ref_unsafe"
    base_sha = str(pr_state.get("baseRefOid") or "").lower()
    if _HEAD_SHA_RE.fullmatch(base_sha) is None:
        return "pr_base_sha_invalid"
    if base_sha != request.expected_base_sha:
        return "expected_base_sha_mismatch"
    head_sha = str(pr_state.get("headRefOid") or "").lower()
    if _HEAD_SHA_RE.fullmatch(head_sha) is None:
        return "pr_head_sha_invalid"
    if request.expected_head_sha is not None and head_sha != request.expected_head_sha:
        return "expected_head_sha_mismatch"
    return None


def _sanitize_validation_command_output(output: str) -> str:
    sanitized = _ANSI_ESCAPE_RE.sub("", output or "")
    sanitized = sanitized.replace("\r\n", "\n").replace("\r", "\n")
    sanitized = re.sub(r"https?://[^\s]+", "[redacted_url]", sanitized)
    sanitized = re.sub(r"(?<![\w./-])/(?:[^\s:/]+/)+[^\s:]+", "[redacted_path]", sanitized)
    sanitized = "".join(
        character
        if character == "\n" or character == "\t" or 32 <= ord(character) < 127
        else "?"
        for character in sanitized
    )
    safe_lines: list[str] = []
    for line in sanitized.split("\n"):
        if _ENV_ASSIGNMENT_LINE_RE.fullmatch(line):
            safe_lines.append("[redacted environment variable]")
            continue
        safe_lines.append(
            _SENSITIVE_OUTPUT_VALUE_RE.sub(r"\1=[redacted]", line).rstrip()
        )
    return "\n".join(safe_lines).strip()


def _validation_receipt_value(value: str, *, limit: int = 900) -> str:
    sanitized = _sanitize_validation_command_output(value)
    if not sanitized:
        return "none"
    sanitized = sanitized[-limit:]
    sanitized = sanitized.replace("[redacted environment variable]", "redacted_env")
    sanitized = sanitized.replace("[redacted_path]", "redacted_path")
    sanitized = sanitized.replace("[redacted_url]", "redacted_url")
    sanitized = re.sub(r"\s+", "_", sanitized.strip())
    sanitized = re.sub(r"[^A-Za-z0-9._:+,@/\[\]{}()#-]+", "_", sanitized).strip("_")
    while ".." in sanitized:
        sanitized = sanitized.replace("..", ".dot.")
    return sanitized[:limit] or "none"


def _validation_command_text(command: tuple[str, ...]) -> str:
    return _validation_receipt_value(shlex.join(command), limit=300)


def _bounded_validation_command_output(output: str) -> str:
    sanitized = _sanitize_validation_command_output(output)
    if not sanitized:
        return "(no output)"
    tail = "\n".join(sanitized.splitlines()[-80:])
    if len(tail) <= VALIDATION_FAILED_OUTPUT_LIMIT:
        return tail
    marker = f"{VALIDATION_FAILED_OUTPUT_TRUNCATED_MARKER}\n"
    return marker + tail[-(VALIDATION_FAILED_OUTPUT_LIMIT - len(marker)) :].lstrip()


_PYTEST_TOTALS_RE = re.compile(
    r"(?P<totals>\d+\s+"
    r"(?:failed|passed|skipped|xfailed|xpassed|error|errors|warnings|deselected)"
    r"(?:,\s*\d+\s+"
    r"(?:failed|passed|skipped|xfailed|xpassed|error|errors|warnings|deselected))*)"
)
_PYTEST_NODE_RE = re.compile(
    r"(?m)^(?P<node>[A-Za-z0-9_./-]+\.py::[^\s]+)\s+(?:FAILED|ERROR|XPASS|XFAIL)"
)
_PYTEST_SHORT_NODE_RE = re.compile(
    r"(?m)^_{2,}\s+(?P<node>[A-Za-z0-9_./-]+\.py::[^_\n]+?)\s+_{2,}\s*$"
)
_VALIDATION_ERROR_SUMMARY_RE = re.compile(
    r"(?m)^\s*(?:E\s+)?(?P<summary>"
    r"(?:AssertionError|Error|RuntimeError|TypeError|ValueError|ImportError|"
    r"ModuleNotFoundError|PermissionError|FileNotFoundError|subprocess\.[A-Za-z]+)"
    r"[: ].*)$"
)


def _validation_pytest_totals(output: str) -> str | None:
    matches = list(_PYTEST_TOTALS_RE.finditer(output or ""))
    if not matches:
        return None
    return _validation_receipt_value(matches[-1].group("totals"), limit=160).replace(
        ",_", ","
    )


def _validation_failing_nodes(output: str) -> list[str]:
    nodes: list[str] = []
    for pattern in (_PYTEST_NODE_RE, _PYTEST_SHORT_NODE_RE):
        for match in pattern.finditer(output or ""):
            node = match.group("node").strip()
            if node and node not in nodes:
                nodes.append(node)
    return nodes[:5]


def _validation_error_summary(output: str) -> str:
    for pattern in (_VALIDATION_ERROR_SUMMARY_RE,):
        for match in pattern.finditer(output or ""):
            summary = match.group("summary").strip()
            if summary:
                return _validation_receipt_value(summary, limit=300)
    for line in reversed((output or "").splitlines()):
        stripped = line.strip()
        if stripped:
            return _validation_receipt_value(stripped, limit=300)
    return "none"


def _validation_failure_phase(command: tuple[str, ...], output: str, exit_code: int) -> str:
    lowered = output.lower()
    if command[:2] == ("git", "diff") or "not a git repository" in lowered:
        return "git_metadata"
    if exit_code in (126, 127) or "no such file or directory" in lowered:
        return "process_start"
    if "permission denied" in lowered:
        return "permissions"
    if "error collecting" in lowered or "collected 0 items" in lowered:
        return "collection"
    if "modulenotfounderror" in lowered or "importerror" in lowered:
        return "missing_dependency"
    if "setup" in lowered and "failed" in lowered:
        return "setup"
    if "teardown" in lowered and "failed" in lowered:
        return "teardown"
    if "assertionerror" in lowered or " failed" in lowered:
        return "call"
    return "process"


def _validation_command_receipt_lines(
    index: int, command: tuple[str, ...], exit_code: int, output: str
) -> list[str]:
    status = "passed" if exit_code == 0 else "failed"
    lines = [
        (
            f"step=validation_profile_command_{index} status={status} "
            f"exit_code={exit_code}"
        ),
        f"validation_command_index={index}",
        f"validation_command_text={_validation_command_text(command)}",
        f"exit_code={exit_code}",
        f"status={status}",
    ]
    totals = _validation_pytest_totals(output)
    if totals is not None:
        lines.append(f"validation_pytest_totals={totals}")
    if exit_code != 0:
        lines.append(
            f"validation_output_tail={_validation_receipt_value(_bounded_validation_command_output(output), limit=VALIDATION_FAILED_OUTPUT_LIMIT)}"
        )
        lines.extend(_missing_dependency_module_lines(output))
        lines.append(
            f"validation_failure_phase={_validation_failure_phase(command, output, exit_code)}"
        )
        for node in _validation_failing_nodes(output):
            lines.append(f"validation_failing_node={_validation_receipt_value(node, limit=260)}")
        lines.append(f"validation_error_summary={_validation_error_summary(output)}")
    return lines


def _validation_command_exception_token(error: BaseException) -> str:
    if isinstance(error, FileNotFoundError):
        return "command_unavailable"
    if isinstance(error, PermissionError):
        return "permission_denied"
    if isinstance(error, subprocess.TimeoutExpired):
        return "timeout"
    if isinstance(error, subprocess.SubprocessError):
        return "subprocess_error"
    return "os_error"


def _validation_command_failure_lines(
    index: int, command: tuple[str, ...], exit_code: int, output: str
) -> list[str]:
    return _validation_command_receipt_lines(index, command, exit_code, output)


_MISSING_DEPENDENCY_MODULE_RES = (
    re.compile(r"ModuleNotFoundError:\s+No module named ['\"](?P<module>[^'\"]+)['\"]"),
    re.compile(r"ImportError:\s+No module named ['\"](?P<module>[^'\"]+)['\"]"),
)


def _missing_dependency_module_lines(output: str) -> list[str]:
    modules: list[str] = []
    for pattern in _MISSING_DEPENDENCY_MODULE_RES:
        for match in pattern.finditer(output or ""):
            module = match.group("module").strip()
            if module and module not in modules:
                modules.append(module)
    return [f"missing_dependency_module={module}" for module in modules]


def _validation_read_command_value(command: list[str], cwd: Path) -> str:
    code, output = run_command(command, cwd=cwd)
    if code != 0:
        return "unavailable"
    return _validation_receipt_value(output.strip(), limit=180)


def _validation_changed_files(base_sha: str, cwd: Path) -> tuple[list[str], str | None]:
    code, output = run_command(
        ["git", "diff", "--name-only", f"{base_sha}...HEAD", "--"], cwd=cwd
    )
    if code != 0:
        return [], "changed_file_discovery_failed"
    files: list[str] = []
    for line in output.splitlines():
        safe_file = _safe_changed_file(line)
        if safe_file is None:
            if line.strip():
                return [], "changed_file_discovery_unsafe"
            continue
        files.append(safe_file)
    return sorted(dict.fromkeys(files)), None


def _cleanup_validation_runtime_artifacts(cwd: Path) -> str | None:
    try:
        cleanup_runtime_artifacts(cwd, strict=True)
    except OSError:
        return "runtime_artifact_cleanup_failed"
    return None


def _validation_worktree_status(cwd: Path) -> tuple[bool, str]:
    cleanup_reason = _cleanup_validation_runtime_artifacts(cwd)
    if cleanup_reason is not None:
        return False, cleanup_reason
    code, output = run_command(["git", "status", "--short"], cwd=cwd)
    if code != 0:
        return False, "status_failed"
    if output.strip():
        return False, "dirty"
    return True, "clean"


def _validation_write_probe(directory: Path, name: str) -> bool:
    probe = directory / name
    created = False
    try:
        with open(probe, "xb"):
            created = True
        probe.unlink()
        return True
    except OSError:
        if created:
            try:
                probe.unlink(missing_ok=True)
            except OSError:
                pass
        return False


def _validation_git_path(command: list[str], cwd: Path) -> Path | None:
    code, output = run_command(command, cwd=cwd)
    if code != 0:
        return None
    path_text = output.strip()
    if not path_text:
        return None
    path = Path(path_text)
    if not path.is_absolute():
        path = cwd / path
    try:
        return path.resolve()
    except OSError:
        return None


def _path_is_bounded(path: Path, bounds: tuple[Path, ...]) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        return False
    for bound in bounds:
        try:
            resolved.relative_to(bound)
            return True
        except ValueError:
            continue
    return False


def _validation_git_worktree_check(
    validation_path: Path, checkout_path: Path
) -> tuple[bool, list[str], str | None]:
    code, output = run_command(
        ["git", "rev-parse", "--is-inside-work-tree"], cwd=validation_path
    )
    is_worktree = code == 0 and output.strip().lower() == "true"
    lines = [f"validation_real_writable_git_worktree={str(False).lower()}"]
    if not is_worktree:
        return False, lines, "validation_not_real_git_worktree"
    try:
        checkout_bound = checkout_path.resolve()
        validation_bound = validation_path.resolve()
    except OSError:
        return False, lines, "validation_path_unresolvable"
    git_dir = _validation_git_path(
        ["git", "rev-parse", "--path-format=absolute", "--git-dir"], validation_path
    )
    common_dir = _validation_git_path(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        validation_path,
    )
    index_path = _validation_git_path(
        ["git", "rev-parse", "--path-format=absolute", "--git-path", "index"],
        validation_path,
    )
    if git_dir is None or common_dir is None or index_path is None:
        return False, lines, "validation_git_metadata_unresolved"
    bounds = (validation_bound, checkout_bound)
    bounded_paths = (git_dir, common_dir, index_path.parent)
    if not all(_path_is_bounded(path, bounds) for path in bounded_paths):
        return False, lines, "validation_git_metadata_outside_bounds"
    if not validation_path.is_dir() or not _validation_write_probe(
        validation_path, ".runner-validation-worktree-write-probe"
    ):
        return False, lines, "validation_worktree_unwritable"
    for probe_dir, probe_name in (
        (git_dir, "runner-validation-gitdir-write-probe"),
        (index_path.parent, "runner-validation-index-write-probe"),
    ):
        if not probe_dir.is_dir() or not _validation_write_probe(probe_dir, probe_name):
            return False, lines, "validation_git_metadata_unwritable"
    lines = [
        f"validation_real_writable_git_worktree={str(True).lower()}",
        f"validation_git_dir={_validation_receipt_value(str(git_dir), limit=180)}",
        f"validation_git_common_dir={_validation_receipt_value(str(common_dir), limit=180)}",
    ]
    return True, lines, None


def _validation_profile_commands(
    profile: str, validated_base_sha: str
) -> tuple[tuple[str, ...], ...]:
    commands: list[tuple[str, ...]] = []
    for command in PR_BRANCH_VALIDATION_PROFILES[profile]:
        commands.append(
            tuple(
                part.replace("{validated_base_sha}", validated_base_sha)
                for part in command
            )
        )
    return tuple(commands)


def _validation_policy(
    *,
    repository: str,
    head_sha: str,
    base_sha: str,
    changed_files: tuple[str, ...] | list[str],
) -> ValidationPolicy:
    """Select commands solely from the immutable base/head file delta.

    Any path which is empty, unsafe, ambiguous, or outside a narrow allowlist
    deliberately falls back to the full suite.  Command arguments are assembled
    only from validated paths and fixed tokens; issue text is never executable.
    """
    files = tuple(sorted(dict.fromkeys(changed_files)))
    safe = bool(files) and all(_safe_changed_file(path) == path for path in files)
    profile = "full_pytest"
    reason = "unclassified_or_shared_change"
    commands: tuple[tuple[str, ...], ...] = PR_BRANCH_VALIDATION_PROFILES[profile]
    reuse_permitted = False

    if safe and all(
        (path.startswith("docs/") or Path(path).name.lower().startswith("readme"))
        and Path(path).suffix.lower() in VALIDATION_DOC_SUFFIXES
        for path in files
    ):
        profile = "docs_only"
        reason = "documentation_only_change"
        commands = (("git", "diff", "--check", "{validated_base_sha}...HEAD"),)
        reuse_permitted = True
    elif safe:
        lowered_repository = repository.lower()
        source_files = tuple(path for path in files if not path.startswith("tests/"))
        test_files = tuple(path for path in files if path.startswith("tests/"))
        all_parts = {part.lower() for path in files for part in Path(path).parts}
        has_exo_identity = "exo" in lowered_repository or "exo" in all_parts or any(
            "exo" in Path(path).name.lower() for path in files
        )
        has_panel_identity = any(
            marker in path.lower()
            for path in files
            for marker in ("panel", "preset", "transform")
        )
        no_shared_change = (
            not (all_parts & VALIDATION_EXO_SHARED_PARTS)
            and not any(Path(path).name.lower() in VALIDATION_DEPENDENCY_FILES for path in files)
        )
        source_allowed = bool(source_files) and all(
            Path(path).suffix.lower() in VALIDATION_EXO_PANEL_SUFFIXES
            for path in source_files
        )
        tests_allowed = bool(test_files) and all(
            (
                path.endswith(".py")
                and Path(path).name.startswith("test_")
                or re.search(r"\.(?:test|spec)\.(?:c|m)?js$", path) is not None
            )
            for path in test_files
        )
        if (
            has_exo_identity
            and has_panel_identity
            and no_shared_change
            and source_allowed
            and tests_allowed
        ):
            pytest_tests = tuple(path for path in test_files if path.endswith(".py"))
            js_tests = tuple(
                path for path in test_files if re.search(r"\.(?:test|spec)\.(?:c|m)?js$", path)
            )
            javascript = tuple(
                path for path in files if Path(path).suffix.lower() in {".js", ".mjs", ".cjs"}
            )
            selected: list[tuple[str, ...]] = []
            if pytest_tests:
                selected.append(("python3", "-m", "pytest", "-q", *pytest_tests))
            if js_tests:
                selected.append(("node", "--test", *js_tests))
            selected.extend(("node", "--check", path) for path in javascript)
            selected.append(("git", "diff", "--check", "{validated_base_sha}...HEAD"))
            profile = "exo_panel_focused"
            reason = "narrow_exo_panel_change_with_affected_tests"
            commands = tuple(selected)
            reuse_permitted = True

    expanded_commands = tuple(
        tuple(part.replace("{validated_base_sha}", base_sha) for part in command)
        for command in commands
    )
    receipt_payload = {
        "schema": "skeleton.validation_policy.v1",
        "repository": repository,
        "head_sha": head_sha.lower(),
        "base_sha": base_sha.lower(),
        "profile": profile,
        "reason": reason,
        "changed_files": files,
        "commands": expanded_commands,
        "reuse_permitted": reuse_permitted,
    }
    receipt = hashlib.sha256(
        json.dumps(receipt_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return ValidationPolicy(profile, reason, expanded_commands, receipt, reuse_permitted)


def _validation_profile_matches_policy(requested_profile: str, policy: ValidationPolicy) -> bool:
    return (
        requested_profile in VALIDATION_EXPLICIT_FULL_GATE_PROFILES
        or requested_profile == policy.profile
    )


def _validation_checkout_metadata_lines(
    validation_path: Path, base_ref: str, base_sha: str
) -> tuple[list[str], str | None, list[str]]:
    changed_files, changed_files_reason = _validation_changed_files(
        base_sha, validation_path
    )
    if changed_files_reason is not None:
        return [
            f"validation_base_ref={_validation_receipt_value(base_ref, limit=80)}",
            f"validation_base_sha={base_sha}",
        ], changed_files_reason, []
    return [
        f"validation_checkout_head_sha={_validation_read_command_value(['git', 'rev-parse', 'HEAD'], validation_path)}",
        f"validation_base_ref={_validation_receipt_value(base_ref, limit=80)}",
        f"validation_base_sha={base_sha}",
        f"validation_changed_files_count={len(changed_files)}",
        *(f"validation_changed_file={path}" for path in changed_files),
        f"python_version={_validation_receipt_value('.'.join(str(part) for part in sys.version_info[:3]), limit=40)}",
    ], None, changed_files


def _validation_allowed_files_match_lines(
    allowed_files: frozenset[str], changed_files: list[str]
) -> tuple[list[str], str | None]:
    allowed_sorted = sorted(allowed_files)
    lines = [
        f"validation_allowed_files_count={len(allowed_sorted)}",
        *(f"validation_allowed_file={path}" for path in allowed_sorted),
    ]
    if set(changed_files) != allowed_files:
        return lines, "allowed_files_changed_files_mismatch"
    return lines, None


def validate_pr_branch(body: str) -> str:
    task_id = VALIDATE_PR_BRANCH
    request, reason = _pr_branch_validation_metadata(body)
    if reason is not None:
        return _maintenance_report("BLOCKED", task_id, [f"reason={reason}"], "not_met")
    assert request is not None

    status_lines = [
        f"repository={request.repository}",
        f"pull_request={request.pr_number}",
        f"validation_profile={request.profile}",
        f"declared_allowed_files_count={len(request.allowed_files)}",
        *(f"declared_allowed_file={path}" for path in sorted(request.allowed_files)),
    ]
    checkout_path, checkout_block_reason = _pr_branch_validation_checkout_path(
        request.repository
    )
    if checkout_path is None or checkout_block_reason is not None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"reason={checkout_block_reason or 'checkout_unavailable'}"],
            "not_met",
        )
    status_lines.append(f"checkout_path={checkout_path}")

    try:
        pr_lookup = _get_pr_branch_validation_state(
            request.repository, request.pr_number
        )
    except Exception:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                "step=read_pr_metadata status=failed",
                "reason=pr_metadata_unavailable",
            ],
            "not_met",
        )
    if isinstance(pr_lookup, tuple):
        pr_state, pr_metadata_source = pr_lookup
    else:
        pr_state = pr_lookup
        pr_metadata_source = "gh"
    status_lines.extend(
        (
            "step=read_pr_metadata status=done",
            f"pr_metadata_source={pr_metadata_source}",
        )
    )

    block_reason = _pr_branch_validation_block_reason(request, pr_state)
    if block_reason is not None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"reason={block_reason}"],
            "not_met",
        )

    head_sha = str(pr_state["headRefOid"]).lower()
    head_ref = str(pr_state.get("headRefName") or "")
    if head_ref:
        status_lines.append(f"head_ref={head_ref}")
    status_lines.append(f"head_sha={head_sha}")
    base_ref = str(pr_state.get("baseRefName") or "main")
    base_sha = str(pr_state["baseRefOid"]).lower()
    status_lines.append(f"expected_base_sha={request.expected_base_sha}")
    status_lines.append(f"pr_base_sha={base_sha}")
    try:
        validation_path = _ensure_safe_validation_worktree_path(
            request.repository,
            _validation_worktree_path(request.repository, request.pr_number),
        )
    except ValueError:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=validation_worktree_path_unsafe"],
            "not_met",
        )

    try:
        validation_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=prepare_validation_parent status=failed"],
            "not_met",
        )
    status_lines.append("step=prepare_validation_parent status=done")

    if validation_path.exists():
        code, _output = run_command(
            ["git", "worktree", "remove", "--force", str(validation_path)],
            cwd=checkout_path,
        )
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [
                    *status_lines,
                    (
                        "step=remove_validation_worktree status=failed "
                        f"exit_code={code}"
                    ),
                ],
                "not_met",
            )
        status_lines.append("step=remove_validation_worktree status=done")

    pr_ref = f"refs/remotes/origin/pr-validation/{request.pr_number}"
    fetch_refspec = f"+refs/pull/{request.pr_number}/head:{pr_ref}"
    code, _output = run_command(
        ["git", "fetch", "origin", fetch_refspec], cwd=checkout_path
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"step=fetch_pr_head status=failed exit_code={code}"],
            "not_met",
        )
    status_lines.append("step=fetch_pr_head status=done")

    code, output = run_command(
        ["git", "rev-parse", f"{pr_ref}^{{commit}}"], cwd=checkout_path
    )
    if code != 0 or output.strip().lower() != head_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=verify_fetched_head status=failed"],
            "not_met",
        )
    status_lines.append("step=verify_fetched_head status=done")

    code, _output = run_command(
        ["git", "worktree", "add", "--detach", str(validation_path), head_sha],
        cwd=checkout_path,
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"step=checkout_validation_head status=failed exit_code={code}",
            ],
            "not_met",
        )
    status_lines.append("step=checkout_validation_head status=done")

    code, output = run_command(["git", "rev-parse", "HEAD"], cwd=validation_path)
    if code != 0 or output.strip().lower() != head_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=verify_validation_head status=failed"],
            "not_met",
        )
    status_lines.append("step=verify_validation_head status=done")

    git_ok, git_lines, git_reason = _validation_git_worktree_check(
        validation_path, checkout_path
    )
    status_lines.extend(git_lines)
    if not git_ok:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"reason={git_reason or 'validation_git_worktree_unusable'}"],
            "not_met",
        )

    metadata_lines, metadata_reason, validation_changed_files = _validation_checkout_metadata_lines(
        validation_path, base_ref, base_sha
    )
    status_lines.extend(metadata_lines)
    if metadata_reason is not None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"reason={metadata_reason}"],
            "not_met",
        )
    allowed_lines, allowed_reason = _validation_allowed_files_match_lines(
        request.allowed_files, validation_changed_files
    )
    status_lines.extend(allowed_lines)
    if allowed_reason is not None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"reason={allowed_reason}"],
            "not_met",
        )
    policy = _validation_policy(
        repository=request.repository,
        head_sha=head_sha,
        base_sha=base_sha,
        changed_files=validation_changed_files,
    )
    status_lines.extend(
        (
            f"validation_selected_profile={policy.profile}",
            f"validation_policy_reason={policy.reason}",
            f"validation_policy_receipt={policy.receipt}",
            f"validation_policy_reuse_permitted={str(policy.reuse_permitted).lower()}",
        )
    )
    if request.policy_receipt is not None and request.policy_receipt != policy.receipt:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=validation_policy_receipt_mismatch"], "not_met"
        )
    explicit_full_gate = request.profile in VALIDATION_EXPLICIT_FULL_GATE_PROFILES
    if not _validation_profile_matches_policy(request.profile, policy):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=validation_profile_changed_scope_mismatch"], "not_met"
        )
    pytest_version = _validation_read_command_value(
        ["python3", "-m", "pytest", "--version"], validation_path
    )
    status_lines.append(f"validation_pytest_version={pytest_version}")
    clean, initial_status = _validation_worktree_status(validation_path)
    status_lines.append(f"validation_initial_status={initial_status}")
    if not clean:
        reason = (
            initial_status
            if initial_status == "runtime_artifact_cleanup_failed"
            else "validation_worktree_not_clean"
        )
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"reason={reason}"],
            "not_met",
        )

    validation_started = time.monotonic()
    selected_commands = (
        _validation_profile_commands(request.profile, base_sha)
        if explicit_full_gate
        else policy.commands
    )
    passed_commands = 0
    for index, command in enumerate(selected_commands, 1):
        try:
            code, output = _run_validation_profile_command(
                list(command), cwd=validation_path
            )
        except (OSError, subprocess.SubprocessError) as error:
            code = 127
            output = _validation_command_exception_token(error)
        status_lines.extend(
            _validation_command_receipt_lines(index, command, code, output)
        )
        if code != 0:
            clean, final_status = _validation_worktree_status(validation_path)
            del clean
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [
                    *status_lines,
                    f"validation_final_status={final_status}",
                ],
                "not_met",
            )
        passed_commands += 1

    clean, final_status = _validation_worktree_status(validation_path)
    status_lines.append(f"validation_final_status={final_status}")
    if not clean:
        reason = (
            final_status
            if final_status == "runtime_artifact_cleanup_failed"
            else "validation_worktree_not_clean_after_commands"
        )
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"reason={reason}"],
            "not_met",
        )
    status_lines.extend(
        (
            f"validation_command_count={len(selected_commands)}",
            f"validation_passed_count={passed_commands}",
            f"validation_duration_ms={max(0, round((time.monotonic() - validation_started) * 1000))}",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _pr_mergeability_inspection_metadata(
    body: str,
) -> tuple[PrMergeabilityInspectionRequest | None, str | None]:
    metadata = (body or "").split("```task", 1)[0]
    repository = _body_field(metadata, "Repository") or REPO
    pr_number = _body_field(metadata, "Pull Request")
    expected_head_sha = _body_field(metadata, "Expected Head SHA")
    if repository not in ALLOWED_TARGET_REPOSITORIES:
        return None, "unsupported_repository"
    if not isinstance(pr_number, str) or not re.fullmatch(r"[1-9]\d*", pr_number):
        return None, "missing_or_invalid_pull_request"
    if (
        expected_head_sha is not None
        and _HEAD_SHA_RE.fullmatch(expected_head_sha) is None
    ):
        return None, "invalid_expected_head_sha"
    return (
        PrMergeabilityInspectionRequest(
            repository=repository,
            pr_number=int(pr_number),
            expected_head_sha=(
                expected_head_sha.lower()
                if isinstance(expected_head_sha, str)
                else None
            ),
        ),
        None,
    )


def _github_api_json(path: str, query: dict[str, str] | None = None) -> object:
    url = f"https://api.github.com{path}"
    if query:
        url = f"{url}?{urllib.parse.urlencode(query)}"
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "skeleton-runner-maintenance",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8") or "null")


def _github_api_list(path: str, key: str | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page = 1
    while True:
        payload = _github_api_json(
            path, {"per_page": "100", "page": str(page)}
        )
        page_items = payload.get(key) if key and isinstance(payload, dict) else payload
        if not isinstance(page_items, list):
            raise RuntimeError("GitHub API list response was malformed")
        items.extend(item for item in page_items if isinstance(item, dict))
        if len(page_items) < 100:
            return items
        page += 1


def _get_pr_mergeability_state(pr_number: int, repository: str = REPO) -> dict[str, Any]:
    if repository not in ALLOWED_TARGET_REPOSITORIES:
        raise RuntimeError("GitHub PR repository was not allowlisted")
    pr_path = f"/repos/{repository}/pulls/{pr_number}"
    pr = _github_api_json(pr_path)
    if not isinstance(pr, dict):
        raise RuntimeError("GitHub PR response was malformed")

    files = _github_api_list(f"{pr_path}/files")
    head_sha = str((pr.get("head") or {}).get("sha") or "")
    base_sha = str((pr.get("base") or {}).get("sha") or "")

    compare: dict[str, Any] = {}
    if _HEAD_SHA_RE.fullmatch(base_sha) and _HEAD_SHA_RE.fullmatch(head_sha):
        compare_payload = _github_api_json(
            f"/repos/{repository}/compare/{base_sha}...{head_sha}"
        )
        if isinstance(compare_payload, dict):
            compare = compare_payload

    combined_status: dict[str, Any] = {}
    check_runs: list[dict[str, Any]] = []
    if _HEAD_SHA_RE.fullmatch(head_sha):
        status_payload = _github_api_json(f"/repos/{repository}/commits/{head_sha}/status")
        if isinstance(status_payload, dict):
            combined_status = status_payload
        check_runs = _github_api_list(
            f"/repos/{repository}/commits/{head_sha}/check-runs", key="check_runs"
        )

    return {
        "pr": pr,
        "files": files,
        "compare": compare,
        "combined_status": combined_status,
        "check_runs": check_runs,
    }


def _github_bool_value(value: object) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return "null"
    return str(value)


def _validation_summary(
    combined_status: dict[str, Any], check_runs: list[dict[str, Any]]
) -> tuple[str, str]:
    statuses = combined_status.get("statuses")
    status_items = statuses if isinstance(statuses, list) else []
    status_state = str(combined_status.get("state") or "").lower()
    if not status_items and not check_runs:
        return "missing", "validation_missing"

    check_states = {
        str(check.get("status") or "").lower() for check in check_runs
    }
    check_conclusions = {
        str(check.get("conclusion") or "").lower()
        for check in check_runs
        if check.get("conclusion") is not None
    }
    checks_success = not check_runs or (
        check_states <= {"completed"}
        and check_conclusions <= {"success", "neutral", "skipped"}
    )
    statuses_success = not status_items or status_state == "success"
    if statuses_success and checks_success:
        return "success", "none"
    return "not_success", "validation_not_success"


def _actual_file_delegated_merge_policy(
    changed_files: tuple[str, ...],
) -> tuple[str, tuple[str, ...]]:
    try:
        decision = DelegatedMergePolicyChecker().check(
            {
                "changed_files": changed_files,
                "clean_pr": True,
                "evidence": {"present": True},
                "risk_level": "green",
                "triggers": (),
            }
        )
    except Exception:
        return "REVIEW_REQUIRED", ()
    return decision.verdict, decision.protected_files_found


def _trusted_validation_receipt_matches(
    report: str,
    *,
    repository: str,
    pr_number: int,
    head_sha: str,
    base_sha: str,
    profile: str,
    policy_receipt: str,
) -> bool:
    return (
        runner_report_status(report) == "DONE"
        and f"maintenance_task_id={VALIDATE_PR_BRANCH}" in report
        and f"repository={repository}" in report
        and f"pull_request={pr_number}" in report
        and f"validation_checkout_head_sha={head_sha}" in report
        and f"validation_base_sha={base_sha}" in report
        and f"validation_selected_profile={profile}" in report
        and f"validation_policy_receipt={policy_receipt}" in report
        and "validation_final_status=clean" in report
        and "success_criteria=met" in report
    )


def _trusted_pr_validation_receipt_state(
    *,
    repository: str,
    pr_number: int,
    head_sha: str,
    base_sha: str,
    changed_files: tuple[str, ...],
) -> tuple[str, str, int | None]:
    policy = _validation_policy(
        repository=repository,
        head_sha=head_sha,
        base_sha=base_sha,
        changed_files=changed_files,
    )
    if not policy.reuse_permitted:
        return "not_success", "validation_receipt_reuse_not_permitted", None
    idempotency_key = _continuation_issue_idempotency_key(
        repository, pr_number, head_sha, base_sha
    )
    code, output = run_command(
        [
            "gh",
            "issue",
            "list",
            "--repo",
            REPO,
            "--label",
            LABEL_AGENT_TASK,
            "--state",
            "all",
            "--search",
            idempotency_key,
            "--json",
            "number,body,labels",
            "--limit",
            "20",
        ]
    )
    if code != 0:
        return "unavailable", "validation_receipt_unavailable", None
    try:
        parsed = json.loads(output or "[]")
    except json.JSONDecodeError:
        return "unavailable", "validation_receipt_unavailable", None
    if not isinstance(parsed, list):
        return "unavailable", "validation_receipt_unavailable", None

    matching_issues: list[tuple[int, list[str]]] = []
    for issue in parsed:
        if not isinstance(issue, dict):
            continue
        if LABEL_AGENT_TASK not in _issue_label_names(issue):
            continue
        bodies = [str(issue.get("body") or "")]
        comments = issue.get("comments")
        if isinstance(comments, list):
            bodies.extend(
                str(comment.get("body") or "")
                for comment in comments
                if isinstance(comment, dict)
            )
        if not any(idempotency_key in body for body in bodies):
            continue
        issue_number = _queue_replenisher_issue_number(issue)
        if issue_number is None:
            continue
        view_code, view_output = run_command(
            [
                "gh",
                "issue",
                "view",
                str(issue_number),
                "--repo",
                REPO,
                "--json",
                "body,comments,labels",
            ]
        )
        if view_code == 0:
            try:
                issue_view = json.loads(view_output or "{}")
            except json.JSONDecodeError:
                return "unavailable", "validation_receipt_unavailable", None
            if not isinstance(issue_view, dict):
                return "unavailable", "validation_receipt_unavailable", None
            if LABEL_AGENT_TASK not in _issue_label_names(issue_view):
                continue
            bodies = [str(issue_view.get("body") or "")]
            view_comments = issue_view.get("comments")
            if isinstance(view_comments, list):
                bodies.extend(
                    str(comment.get("body") or "")
                    for comment in view_comments
                    if isinstance(comment, dict)
                )
        matching_issues.append((issue_number, bodies))

    if len(matching_issues) > 1:
        return "unavailable", "duplicate_validation_receipts", None
    if not matching_issues:
        return "missing", "validation_receipt_missing", None

    issue_number, bodies = matching_issues[0]
    for body in bodies:
        if _trusted_validation_receipt_matches(
            body,
            repository=repository,
            pr_number=pr_number,
            head_sha=head_sha,
            base_sha=base_sha,
            profile=policy.profile,
            policy_receipt=policy.receipt,
        ):
            return "success", "none", issue_number
    return "not_success", "validation_receipt_not_success", issue_number


def _pr_mergeability_next_action(
    pr: dict[str, Any],
    compare: dict[str, Any],
    validation_state: str,
    delegated_merge_verdict: str,
    request: PrMergeabilityInspectionRequest,
) -> tuple[str, str, str]:
    state = str(pr.get("state") or "").upper()
    head_sha = str((pr.get("head") or {}).get("sha") or "").lower()
    mergeable = pr.get("mergeable")
    mergeable_state = str(pr.get("mergeable_state") or "").lower()
    behind_by = compare.get("behind_by")
    compare_status = str(compare.get("status") or "").lower()

    if state != "OPEN":
        return "BLOCKED", "pr_not_open", "obsolete_close_or_reopen_request"
    if request.expected_head_sha is not None and head_sha != request.expected_head_sha:
        return "BLOCKED", "expected_head_sha_mismatch", "refresh_inspection_request"
    if pr.get("draft") is True:
        return "BLOCKED", "pr_is_draft", "mark_pr_ready_for_review"
    if (
        isinstance(behind_by, int)
        and behind_by > 0
        or compare_status in {"behind", "diverged"}
        or mergeable_state == "behind"
    ):
        return "BLOCKED", "branch_behind_or_diverged", "refresh_pr_branch"
    if mergeable is False or mergeable_state in {"dirty", "blocked"}:
        return "BLOCKED", "pr_has_merge_conflicts", "resolve_merge_conflicts"
    if delegated_merge_verdict != AUTO_MERGE_ALLOWED:
        return "NEEDS_OPERATOR", "delegated_merge_policy_requires_operator", "operator_review_required"
    if validation_state == "missing":
        return "BLOCKED", "validation_missing", "run_required_validation"
    if validation_state == "unavailable":
        return "BLOCKED", "validation_receipt_unavailable", "retry_validation_receipt_lookup"
    if validation_state != "success":
        return "BLOCKED", "validation_not_success", "wait_for_or_fix_validation"
    if mergeable is True:
        return "DONE", "none", "mark_ready_or_merge"
    return "BLOCKED", "mergeability_unknown", "refresh_mergeability_inspection"


def inspect_pr_mergeability(body: str) -> str:
    task_id = INSPECT_PR_MERGEABILITY
    request, reason = _pr_mergeability_inspection_metadata(body)
    if reason is not None:
        return _maintenance_report("BLOCKED", task_id, [f"reason={reason}"], "not_met")
    assert request is not None

    status_lines = [f"repository={request.repository}", f"pull_request={request.pr_number}"]
    try:
        state = _get_pr_mergeability_state(request.pr_number, request.repository)
    except Exception:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_pr_metadata status=failed"],
            "not_met",
        )

    pr = state["pr"]
    files = state["files"]
    compare = state["compare"]
    combined_status = state["combined_status"]
    check_runs = state["check_runs"]

    base = pr.get("base") if isinstance(pr.get("base"), dict) else {}
    head = pr.get("head") if isinstance(pr.get("head"), dict) else {}
    base_repo = base.get("repo") if isinstance(base.get("repo"), dict) else {}
    if base_repo.get("full_name") != request.repository:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=unsupported_repository"],
            "not_met",
        )

    changed_files = [
        str(file.get("filename"))
        for file in files
        if isinstance(file.get("filename"), str)
    ]
    delegated_verdict, protected_files = _actual_file_delegated_merge_policy(
        tuple(changed_files)
    )
    status_validation_state, status_validation_reason = _validation_summary(
        combined_status, check_runs
    )
    receipt_issue: int | None = None
    head_sha = str(head.get("sha") or "").lower()
    base_sha = str(base.get("sha") or "").lower()
    if (
        delegated_verdict == AUTO_MERGE_ALLOWED
        and status_validation_state == "success"
        and _HEAD_SHA_RE.fullmatch(head_sha) is not None
        and _HEAD_SHA_RE.fullmatch(base_sha) is not None
        and isinstance(pr.get("number"), int)
    ):
        validation_state, validation_reason, receipt_issue = (
            _trusted_pr_validation_receipt_state(
                repository=request.repository,
                pr_number=int(pr["number"]),
                head_sha=head_sha,
                base_sha=base_sha,
                changed_files=tuple(changed_files),
            )
        )
    else:
        validation_state, validation_reason = (
            status_validation_state,
            status_validation_reason,
        )
    report_status, reason, next_action = _pr_mergeability_next_action(
        pr, compare, validation_state, delegated_verdict, request
    )
    mergeable = _github_bool_value(pr.get("mergeable"))
    mergeable_state = str(pr.get("mergeable_state") or "unknown")
    status_lines.extend(
        (
            "step=read_pr_metadata status=done",
            f"pr_state={str(pr.get('state') or '').lower()}",
            f"draft={_github_bool_value(pr.get('draft'))}",
            f"base_branch={base.get('ref')}",
            f"base_sha={base.get('sha')}",
            f"head_branch={head.get('ref')}",
            f"head_sha={head.get('sha')}",
            f"mergeable={mergeable}",
            f"mergeable_state={mergeable_state}",
            f"changed_file_count={len(changed_files)}",
            f"changed_files={','.join(changed_files) if changed_files else '(none)'}",
            f"delegated_merge_verdict={delegated_verdict}",
            f"protected_changed_files_count={len(protected_files)}",
            *(f"protected_changed_file={path}" for path in protected_files),
            f"compare_status={compare.get('status', 'unknown')}",
            f"ahead_by={compare.get('ahead_by', 'unknown')}",
            f"behind_by={compare.get('behind_by', 'unknown')}",
            f"validation_state={validation_state}",
            *(
                [f"validation_receipt_issue={receipt_issue}"]
                if receipt_issue is not None
                else []
            ),
            f"reason={reason if reason != 'none' else validation_reason}",
            f"next_action={next_action}",
        )
    )
    return _maintenance_report(
        report_status,
        task_id,
        status_lines,
        "met" if report_status == "DONE" else "not_met",
    )


def _safe_issue_publish_file_path(path: str) -> bool:
    relative_path = Path(path)
    return (
        path == path.strip()
        and path != ""
        and not path.startswith(".github/workflows/")
        and not relative_path.is_absolute()
        and ".." not in relative_path.parts
        and _SAFE_CHANGED_FILE_RE.fullmatch(path) is not None
    )


def _issue_publish_allowed_files(metadata: str) -> tuple[frozenset[str], str | None]:
    yaml_allowed_files = _metadata_yaml_value(metadata, "allowed_files")
    if yaml_allowed_files is not None:
        if not isinstance(yaml_allowed_files, list):
            return frozenset(), "invalid_allowed_files"
        allowed_files_from_yaml: list[str] = []
        for allowed_path in yaml_allowed_files:
            if not isinstance(allowed_path, str) or not _safe_issue_publish_file_path(
                allowed_path
            ):
                return frozenset(), "invalid_allowed_files"
            allowed_files_from_yaml.append(allowed_path)
        if not allowed_files_from_yaml:
            return frozenset(), "missing_allowed_files"
        if len(set(allowed_files_from_yaml)) != len(allowed_files_from_yaml):
            return frozenset(), "invalid_allowed_files"
        return frozenset(allowed_files_from_yaml), None

    lines = (metadata or "").splitlines()
    for index, line in enumerate(lines):
        if re.fullmatch(r"\s*(?:Allowed Files|allowed_files):\s*", line):
            allowed_files: list[str] = []
            for item in lines[index + 1 :]:
                if re.fullmatch(r"\s*[A-Za-z][A-Za-z0-9 _-]{0,80}:\s*.*", item):
                    break
                if re.fullmatch(r"\s*```\s*(?:yaml|yml)?\s*", item):
                    break
                match = re.fullmatch(r"\s*-\s+(?P<path>\S(?:.*\S)?)\s*", item)
                if match is None:
                    if item.strip():
                        return frozenset(), "invalid_allowed_files"
                    continue
                allowed_path = match.group("path")
                if not _safe_issue_publish_file_path(allowed_path):
                    return frozenset(), "invalid_allowed_files"
                allowed_files.append(allowed_path)
            if not allowed_files:
                return frozenset(), "missing_allowed_files"
            if len(set(allowed_files)) != len(allowed_files):
                return frozenset(), "invalid_allowed_files"
            return frozenset(allowed_files), None
    return frozenset(), "missing_allowed_files"


def _issue_publish_pr_title(
    metadata: str, source_issue_number: int
) -> tuple[str, str | None]:
    pr_title = _body_field(metadata, "PR Title")
    if pr_title is None:
        return f"Runner task #{source_issue_number}", None
    if (
        not pr_title
        or len(pr_title) > 180
        or any(ord(character) < 32 for character in pr_title)
        or _ENV_ASSIGNMENT_LINE_RE.fullmatch(pr_title) is not None
    ):
        return "", "invalid_pr_title"
    return pr_title, None


def _safe_issue_publish_branch_name(branch: str) -> bool:
    return (
        bool(branch)
        and branch == branch.strip()
        and ".." not in branch
        and not branch.startswith("/")
        and not branch.endswith("/")
        and "//" not in branch
        and re.fullmatch(
            r"runner/(?:issue-[1-9]\d*|[A-Za-z0-9._-]+-issue-[1-9]\d*)"
            r"(?:-[A-Za-z0-9][A-Za-z0-9._-]{0,79})?",
            branch,
        )
        is not None
    )


def _safe_issue_publish_base_branch(branch: str) -> bool:
    return (
        bool(branch)
        and branch == branch.strip()
        and not branch.startswith(("/", "-"))
        and not branch.endswith("/")
        and ".." not in branch
        and "//" not in branch
        and re.fullmatch(r"[A-Za-z0-9._/-]+", branch) is not None
    )


def _issue_worktree_publish_base_failure(
    base_branch: str, base_sha: str | None, *, target_project_route: bool
) -> str | None:
    if target_project_route:
        if not _safe_target_base_branch_name(base_branch):
            return "missing_or_invalid_base_branch"
        if base_sha is not None and _HEAD_SHA_RE.fullmatch(base_sha) is None:
            return "missing_or_invalid_base_sha"
        if base_branch != "main" and base_sha is None:
            return "missing_or_invalid_base_sha"
        return None
    if not _safe_issue_publish_base_branch(base_branch):
        return "missing_or_invalid_base_branch"
    return None


def _issue_publish_bool_field(
    metadata: str, field: str, *, default: bool | None = None
) -> tuple[bool | None, str | None]:
    value = _body_field(metadata, field)
    if value is None:
        return default, None
    lowered = value.lower()
    if lowered == "true":
        return True, None
    if lowered == "false":
        return False, None
    return None, f"invalid_{field.lower().replace(' ', '_')}"


def _registered_publish_existing_target_repository(
    repository: str | None,
    target_project: str | None = None,
) -> tuple[str | None, str | None, Path | None, str | None]:
    if repository == REPO:
        if target_project not in (None, "skeleton"):
            return None, None, None, "unsupported_repository"
        return "skeleton", REPO, None, None
    if repository is None:
        return None, None, None, "missing_target_repository"
    project_tree = load_runner_project_tree()
    try:
        project = get_project_by_repo(project_tree, repository)
    except (KeyError, ValueError):
        return None, None, None, "unsupported_repository"
    if target_project is not None:
        try:
            project_from_target = get_project(project_tree, target_project)
        except (KeyError, ValueError):
            return None, None, None, "unsupported_repository"
        if project_from_target != project:
            return None, None, None, "unsupported_repository"
    if project.get("public") is not True or project.get("runner_enabled") is not True:
        return None, None, None, "unsupported_repository"
    canonical_repository = project.get("repo")
    if canonical_repository != repository:
        return None, None, None, "unsupported_repository"
    projects = project_tree.get("projects")
    project_id = None
    if isinstance(projects, dict):
        for candidate_project_id, candidate in projects.items():
            if candidate == project:
                project_id = candidate_project_id
                break
    if not isinstance(project_id, str) or not project_id:
        return None, None, None, "unsupported_repository"
    return project_id, repository, Path(project["worktree_root"]), None


def _issue_worktree_publish_inspection_metadata(
    body: str,
    *,
    require_repository: bool = False,
    explicit_recovery_route: bool = False,
    target_project_route: bool = False,
) -> tuple[IssueWorktreePublishInspectionRequest | None, str | None]:
    metadata = (body or "").split("```task", 1)[0]
    repository = None
    target_project = "skeleton"
    target_worktree_root: Path | None = None
    if target_project_route:
        if (
            _body_field(metadata, "Worktree Path") is not None
            or _body_field(metadata, "Issue Worktree") is not None
            or _body_field(metadata, "Source Worktree") is not None
        ):
            return None, "path_input_not_allowed"
        raw_target_project = _body_field(metadata, "Target Project")
        raw_target_repository = _body_field(metadata, "Target Repository")
        if raw_target_project is None:
            return None, "missing_target_project"
        if raw_target_repository is None:
            return None, "missing_target_repository"
        project_tree = load_runner_project_tree()
        try:
            project_from_project = get_project(project_tree, raw_target_project)
            project_from_repository = get_project_by_repo(
                project_tree, raw_target_repository
            )
        except (KeyError, ValueError):
            return None, "unsupported_target_project_or_repository"
        if project_from_project != project_from_repository:
            return None, "target_project_repository_mismatch"
        if project_from_project.get("public") is not True:
            return None, "target_repository_not_public"
        if project_from_project.get("runner_enabled") is not True:
            return None, "target_project_runner_disabled"
        if project_from_project.get("repo") != raw_target_repository:
            return None, "target_repository_metadata_mismatch"
        target_project = raw_target_project
        repository = raw_target_repository
        target_worktree_root = Path(project_from_project["worktree_root"])
    else:
        repository = (
            _body_field(metadata, "Target Repository")
            if explicit_recovery_route
            else _body_field(metadata, "Repository")
        )
        if explicit_recovery_route:
            (
                target_project,
                repository,
                target_worktree_root,
                target_repository_reason,
            ) = _registered_publish_existing_target_repository(
                repository, _body_field(metadata, "Target Project")
            )
            if target_repository_reason is not None:
                return None, target_repository_reason
    source_issue = _body_field(metadata, "Source Issue")
    source_repository = (
        _body_field(metadata, "Source Repository")
        if target_project_route
        else QUEUE_REPOSITORY
    )
    expected_branch = (
        _body_field(metadata, "Output Branch")
        if explicit_recovery_route or target_project_route
        else _body_field(metadata, "Expected Branch")
    )
    base_branch = _body_field(metadata, "Base Branch") or "main"
    base_sha = _normalize_optional_text(_body_field(metadata, "Base SHA"))
    if base_sha is not None:
        base_sha = base_sha.lower()
    recovery_worktree = _normalize_optional_text(
        _body_field(metadata, "Recovery Worktree")
    )
    draft_pr, draft_pr_reason = _issue_publish_bool_field(
        metadata, "Draft PR", default=True
    )
    allowed_files, allowed_files_reason = _issue_publish_allowed_files(metadata)

    if (
        not explicit_recovery_route
        and not target_project_route
        and require_repository
        and repository != REPO
    ):
        return None, "unsupported_repository"
    if (
        not explicit_recovery_route
        and not target_project_route
        and repository is not None
        and repository != REPO
    ):
        return None, "unsupported_repository"
    if (explicit_recovery_route or target_project_route) and repository is None:
        return None, "missing_target_repository"
    if source_repository is None:
        source_repository = QUEUE_REPOSITORY
    if target_project_route and source_repository not in ALLOWED_TARGET_REPOSITORIES:
        return None, "unsupported_source_repository"
    if not isinstance(source_issue, str) or re.fullmatch(r"[1-9]\d*", source_issue) is None:
        return None, "missing_or_invalid_source_issue"
    source_issue_number = int(source_issue)
    required_branch = issue_branch(source_issue_number, source_repository)
    if explicit_recovery_route or target_project_route:
        if not isinstance(expected_branch, str) or not _safe_issue_publish_branch_name(
            expected_branch
        ):
            return None, "missing_or_invalid_output_branch"
    elif expected_branch != required_branch:
        return None, "missing_or_invalid_expected_branch"
    explicit_cross_branch_existing_pr = (
        explicit_recovery_route
        and not target_project_route
        and isinstance(expected_branch, str)
        and _declared_existing_pr_number(body) is not None
        and _issue_worktree_publish_dual_branch_override_metadata(
            metadata,
            source_issue=source_issue_number,
            output_branch=expected_branch,
        )
    )
    if (
        (explicit_recovery_route or target_project_route)
        and expected_branch != required_branch
        and not explicit_cross_branch_existing_pr
    ):
        return None, "output_branch_mismatch"
    base_reason = _issue_worktree_publish_base_failure(
        base_branch, base_sha, target_project_route=target_project_route
    )
    if base_reason is not None:
        return None, base_reason
    if explicit_recovery_route and base_branch != "main":
        return None, "unsupported_base_branch"
    if explicit_recovery_route and base_sha is not None:
        return None, "unsupported_metadata_field"
    if recovery_worktree is not None:
        if not target_project_route:
            return None, "unsupported_metadata_field"
        if base_sha is None:
            return None, "recovery_worktree_base_sha_required"
        expected_recovery_worktree = _bounded_wrong_base_recovery_path(
            Path(_source_issue_slug(source_issue_number, source_repository)),
            base_sha,
        ).name
        if recovery_worktree != expected_recovery_worktree:
            return None, "recovery_worktree_mismatch"
    if draft_pr_reason is not None:
        return None, draft_pr_reason
    if (explicit_recovery_route or target_project_route) and draft_pr is not True:
        return None, "draft_pr_required"
    if allowed_files_reason is not None:
        return None, allowed_files_reason
    pr_title, pr_title_reason = _issue_publish_pr_title(metadata, source_issue_number)
    if pr_title_reason is not None:
        return None, pr_title_reason

    return (
        IssueWorktreePublishInspectionRequest(
            repository=repository or REPO,
            source_issue=source_issue_number,
            expected_branch=expected_branch,
            allowed_files=allowed_files,
            pr_title=pr_title,
            base_branch=base_branch,
            base_sha=base_sha if target_project_route else None,
            draft_pr=bool(draft_pr),
            target_project=target_project,
            worktree_root=target_worktree_root,
            target_project_route=target_project_route,
            source_repository=source_repository,
            recovery_worktree=recovery_worktree,
        ),
        None,
    )


_EXISTING_PR_PUBLISH_ALLOWED_METADATA_FIELDS = frozenset(
    (
        "Mode",
        "Maintenance Task ID",
        "Repository",
        "Source Issue",
        "Expected Source Branch",
        "Pull Request",
        "Expected PR Head SHA",
        "Expected PR Head Branch",
        "Approval Reference",
        "Operator Approval",
        "Allowed Files",
    )
)


REGISTERED_WORKTREE_OVERLAY_PACKETS: dict[str, RegisteredWorktreeOverlayPacket] = {
    "home_edge_1640_to_pr_1638": RegisteredWorktreeOverlayPacket(
        packet_id="home_edge_1640_to_pr_1638",
        source_issue=1640,
        source_branch="runner/issue-1640",
        pr_number=1638,
        target_branch="runner/issue-1630",
        target_head_sha="1f6c0463682f7c36a8b3f3e44182571d8323ee19",
        allowed_files=(
            "core/home_edge/visual_capture.py",
            "scripts/runner_poll_github_tasks.py",
            "tests/test_home_edge_visual_capture.py",
            "tests/test_runner_poll_github_tasks.py",
            "tests/test_home_edge_profile.py",
        ),
    ),
    "docs_1668_to_pr_1670": RegisteredWorktreeOverlayPacket(
        packet_id="docs_1668_to_pr_1670",
        source_issue=1668,
        source_branch="runner/issue-1668",
        pr_number=1670,
        target_branch="runner/issue-1668",
        target_head_sha="6efc9e389c50b59a46866ed041a914aa404a40b0",
        allowed_files=(
            "docs/NOTEBOOKLM_SOURCEPACK.md",
            "docs/OPEN_WORK_TRIAGE.md",
            "docs/RUNNER_QUEUE_STATUS.md",
            "projects/skeleton/STATE.yaml",
        ),
    ),
}


_REGISTERED_WORKTREE_OVERLAY_ALLOWED_METADATA_FIELDS = frozenset(
    (
        "Mode",
        "Maintenance Task ID",
        "Recovery Packet",
        "Approval Reference",
        "Operator Approval",
    )
)


def _metadata_field_names(metadata: str) -> frozenset[str]:
    names: set[str] = set()
    for line in (metadata or "").splitlines():
        match = re.fullmatch(r"\s*(?P<name>[A-Za-z][A-Za-z ]+):\s*.*", line)
        if match is not None:
            names.add(match.group("name"))
    return frozenset(names)


def _existing_pr_publish_metadata(
    body: str,
) -> tuple[IssueWorktreeExistingPrPublishRequest | None, str | None]:
    metadata = _metadata_before_task(body)
    fields = _metadata_field_names(metadata)
    if not fields <= _EXISTING_PR_PUBLISH_ALLOWED_METADATA_FIELDS:
        return None, "unsupported_metadata_field"
    repository = _body_field(metadata, "Repository")
    source_issue = _body_field(metadata, "Source Issue")
    expected_source_branch = _body_field(metadata, "Expected Source Branch")
    pr_number = _body_field(metadata, "Pull Request")
    expected_pr_head_sha = _body_field(metadata, "Expected PR Head SHA")
    expected_pr_head_branch = _body_field(metadata, "Expected PR Head Branch")
    operator_approval = _body_field(metadata, "Operator Approval")
    allowed_files, allowed_files_reason = _issue_publish_allowed_files(metadata)

    if repository != REPO:
        return None, "unsupported_repository"
    if not isinstance(source_issue, str) or re.fullmatch(r"[1-9]\d*", source_issue) is None:
        return None, "missing_or_invalid_source_issue"
    source_issue_number = int(source_issue)
    required_source_branch = f"runner/issue-{source_issue_number}"
    if expected_source_branch != required_source_branch:
        return None, "missing_or_invalid_expected_source_branch"
    if not isinstance(pr_number, str) or re.fullmatch(r"[1-9]\d*", pr_number) is None:
        return None, "missing_or_invalid_pull_request"
    if (
        not isinstance(expected_pr_head_sha, str)
        or _HEAD_SHA_RE.fullmatch(expected_pr_head_sha) is None
    ):
        return None, "invalid_expected_pr_head_sha"
    if (
        not isinstance(expected_pr_head_branch, str)
        or not _safe_issue_publish_branch_name(expected_pr_head_branch)
    ):
        return None, "missing_or_invalid_expected_pr_head_branch"
    if not expected_pr_head_branch.startswith("runner/issue-"):
        return None, "missing_or_invalid_expected_pr_head_branch"
    if operator_approval != PUBLISH_ISSUE_WORKTREE_TO_EXISTING_PR:
        return None, "missing_operator_approval"
    if allowed_files_reason is not None:
        return None, allowed_files_reason
    return (
        IssueWorktreeExistingPrPublishRequest(
            repository=repository,
            source_issue=source_issue_number,
            expected_source_branch=expected_source_branch,
            pr_number=int(pr_number),
            expected_pr_head_sha=expected_pr_head_sha.lower(),
            expected_pr_head_branch=expected_pr_head_branch,
            allowed_files=allowed_files,
        ),
        None,
    )


def _issue_publish_worktree_path(issue_number: int) -> Path:
    return worktree_root() / f"issue-{issue_number}"


def _ensure_safe_issue_publish_worktree_path(path: str | Path) -> Path:
    root = worktree_root().resolve(strict=False)
    candidate = Path(path).expanduser().resolve(strict=False)
    if candidate == root:
        raise ValueError("issue worktree cannot be the worktree root")
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("issue worktree is outside runner worktree root") from exc
    return candidate


def _target_project_issue_worktree_path(
    request: IssueWorktreePublishInspectionRequest,
) -> Path:
    if request.worktree_root is None:
        raise ValueError("target project worktree root is missing")
    if request.recovery_worktree is not None:
        return request.worktree_root / request.recovery_worktree
    return request.worktree_root / _source_issue_slug(
        request.source_issue, request.source_repository
    )


def _ensure_safe_target_project_issue_publish_worktree_path(
    request: IssueWorktreePublishInspectionRequest,
) -> Path:
    if request.worktree_root is None:
        raise ValueError("target project worktree root is missing")
    root = request.worktree_root.resolve(strict=False)
    candidate = _target_project_issue_worktree_path(request).resolve(strict=False)
    if candidate == root:
        raise ValueError("issue worktree cannot be the target project worktree root")
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("issue worktree is outside target project worktree root") from exc
    expected_name = request.recovery_worktree or _source_issue_slug(
        request.source_issue, request.source_repository
    )
    if candidate.name != expected_name:
        raise ValueError("issue worktree path does not end with the source issue")
    return candidate


def _git_status_path_lines(output: str) -> list[str]:
    return [line.strip() for line in (output or "").splitlines() if line.strip()]


_ISSUE_WORKTREE_ID_RE = re.compile(r"issue-[1-9]\d*")


def _body_list_items(metadata: str, field_names: tuple[str, ...]) -> list[str] | None:
    field_pattern = "|".join(re.escape(field_name) for field_name in field_names)
    for index, line in enumerate((metadata or "").splitlines()):
        if re.fullmatch(rf"\s*(?:{field_pattern}):\s*", line):
            items: list[str] = []
            for item in (metadata or "").splitlines()[index + 1 :]:
                if re.fullmatch(r"\s*[A-Za-z][A-Za-z ]+:\s*.*", item):
                    break
                match = re.fullmatch(r"\s*-\s+(?P<value>\S(?:.*\S)?)\s*", item)
                if match is None:
                    if item.strip():
                        return []
                    continue
                items.append(match.group("value"))
            return items
    return None


QUEUE_REPLENISHER_TARGET_MIN_DEPTH = 3
QUEUE_REPLENISHER_TARGET_MAX_DEPTH = 6
QUEUE_REPLENISHER_CANDIDATE_LABEL = "runner:backlog"
QUEUE_REPLENISHER_DISCOVERY_LABELS = (
    LABEL_AGENT_TASK,
    QUEUE_REPLENISHER_CANDIDATE_LABEL,
)
QUEUE_REPLENISHER_TERMINAL_LABELS = frozenset(
    (
        LABEL_DONE,
        LABEL_BLOCKED,
        "runner:cancelled",
        "runner:failed",
        "runner:error",
    )
)
QUEUE_REPLENISHER_NEEDS_OPERATOR_LABELS = frozenset(
    (
        LABEL_NEEDS_OPERATOR,
        "needs-operator",
        "NEEDS_OPERATOR",
        "status:NEEDS_OPERATOR",
    )
)
QUEUE_REPLENISHER_PRIVATE_LABELS = frozenset(
    ("privacy:private", "privacy:PRIVATE", "private", "payload:private")
)
QUEUE_REPLENISHER_PUBLIC_SAFE_LABELS = frozenset(
    ("privacy:public-safe", "privacy:PUBLIC_SAFE", "public-safe")
)


def _queue_replenisher_issue_number(issue: Mapping[str, Any]) -> int | None:
    number = issue.get("number")
    if isinstance(number, int) and not isinstance(number, bool):
        return number
    return None


def _queue_replenisher_metadata(issue: Mapping[str, Any]) -> str:
    return _metadata_before_task(str(issue.get("body") or ""))


def _queue_replenisher_task_fields(issue: Mapping[str, Any]) -> Mapping[str, Any]:
    return _shadow_task_block_mapping(str(issue.get("body") or ""))


def _queue_replenisher_field(
    issue: Mapping[str, Any], public_field: str, typed_key: str
) -> object:
    task_fields = _queue_replenisher_task_fields(issue)
    if typed_key in task_fields:
        return task_fields[typed_key]
    metadata = _queue_replenisher_metadata(issue)
    for field in (public_field, typed_key):
        multiline = _metadata_multiline_value(metadata, field)
        if multiline is not None:
            return multiline
        match = re.search(
            rf"^[^\S\r\n]*{re.escape(field)}:[^\S\r\n]*"
            r"(?P<value>\S(?:[^\r\n]*\S)?)[^\S\r\n]*$",
            metadata,
            re.MULTILINE,
        )
        if match is not None:
            return match.group("value")
    return _metadata_yaml_value(metadata, typed_key)


def _queue_replenisher_privacy_boundary(issue: Mapping[str, Any]) -> str | None:
    value = _queue_replenisher_field(issue, "Privacy Boundary", "privacy_boundary")
    return value.strip() if isinstance(value, str) and value.strip() else None


def _queue_replenisher_schema(issue: Mapping[str, Any]) -> str | None:
    value = _queue_replenisher_field(issue, "Schema", "schema")
    return value.strip() if isinstance(value, str) and value.strip() else None


def _queue_replenisher_has_explicit_public_safe_boundary(
    issue: Mapping[str, Any]
) -> bool:
    boundary = _queue_replenisher_privacy_boundary(issue)
    return boundary is not None and boundary.upper().startswith("PUBLIC_SAFE")


def _queue_replenisher_privacy_block_reason(issue: Mapping[str, Any]) -> str | None:
    labels = _issue_label_names(issue)
    if labels & QUEUE_REPLENISHER_PRIVATE_LABELS:
        return "private_label"

    boundary = _queue_replenisher_privacy_boundary(issue)
    if boundary is not None:
        normalized = boundary.upper()
        if normalized.startswith("PRIVATE") or normalized.endswith("_PRIVATE"):
            return "private_privacy_boundary"
        if normalized.startswith("PUBLIC_SAFE"):
            return None
        return "unsupported_privacy_boundary"

    schema = _queue_replenisher_schema(issue)
    if schema is not None and "PRIVATE" in schema.upper():
        return "private_schema"
    if labels & QUEUE_REPLENISHER_PUBLIC_SAFE_LABELS:
        return None
    return "missing_public_safe_privacy_boundary"


def queue_replenisher_issue_is_public_safe(issue: Mapping[str, Any]) -> bool:
    return _queue_replenisher_privacy_block_reason(issue) is None


def _queue_replenisher_allowed_files(issue: Mapping[str, Any]) -> frozenset[str]:
    value = _queue_replenisher_field(issue, "Allowed Files", "allowed_files")
    files = _shadow_csv_or_sequence(value)
    if not files:
        files = tuple(
            _body_list_items(
                _queue_replenisher_metadata(issue), ("Allowed Files",)
            )
            or ()
        )
    return frozenset(files)


def _queue_replenisher_protected_files(issue: Mapping[str, Any]) -> frozenset[str]:
    value = _queue_replenisher_field(issue, "Protected Files", "protected_files")
    files = _shadow_csv_or_sequence(value)
    if not files:
        files = tuple(
            _body_list_items(
                _queue_replenisher_metadata(issue), ("Protected Files",)
            )
            or ()
        )
    return frozenset(files)


_QUEUE_REPLENISHER_DEPENDENCY_FIELDS = ("Depends On", "Depends on", "depends_on")
_QUEUE_REPLENISHER_UNSUPPORTED_DEPENDENCY_FIELDS = ("Dependencies",)


def _queue_replenisher_dependency_value(issue: Mapping[str, Any]) -> object:
    task_fields = _queue_replenisher_task_fields(issue)
    if "depends_on" in task_fields:
        return task_fields["depends_on"]
    metadata = _queue_replenisher_metadata(issue)
    for field in _QUEUE_REPLENISHER_DEPENDENCY_FIELDS:
        multiline = _metadata_multiline_value(metadata, field)
        if multiline is not None:
            return multiline
        match = re.search(
            rf"^[^\S\r\n]*{re.escape(field)}:[^\S\r\n]*"
            r"(?P<value>\S(?:[^\r\n]*\S)?)[^\S\r\n]*$",
            metadata,
            re.MULTILINE,
        )
        if match is not None:
            return match.group("value")
    return _metadata_yaml_value(metadata, "depends_on")


def _queue_replenisher_dependency_field_present(issue: Mapping[str, Any]) -> bool:
    task_fields = _queue_replenisher_task_fields(issue)
    if "depends_on" in task_fields:
        return True
    metadata = _queue_replenisher_metadata(issue)
    return any(
        _metadata_has_field(metadata, field)
        for field in (
            *_QUEUE_REPLENISHER_DEPENDENCY_FIELDS,
            *_QUEUE_REPLENISHER_UNSUPPORTED_DEPENDENCY_FIELDS,
        )
    ) or _metadata_yaml_value(metadata, "depends_on") is not None


def _queue_replenisher_dependencies(issue: Mapping[str, Any]) -> frozenset[int]:
    valid, dependencies = _queue_replenisher_dependency_parse(issue)
    return dependencies if valid else frozenset()


def _queue_replenisher_dependency_parse(
    issue: Mapping[str, Any],
) -> tuple[bool, frozenset[int]]:
    value = _queue_replenisher_dependency_value(issue)
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            loaded_value = yaml.safe_load(value)
        except yaml.YAMLError:
            loaded_value = value
        if isinstance(loaded_value, list):
            value = loaded_value
    dependencies = list(_shadow_csv_or_sequence(value))
    if not dependencies:
        if _queue_replenisher_dependency_field_present(issue):
            return False, frozenset()
        return True, frozenset()
    numbers: set[int] = set()
    for dependency in dependencies:
        match = re.fullmatch(r"#(?P<number>[1-9]\d*)", dependency.strip())
        if match is None:
            return False, frozenset()
        numbers.add(int(match.group("number")))
    return True, frozenset(numbers)


_QUEUE_REPLENISHER_INTENT_WORD_RE = re.compile(r"[^a-z0-9]+")


def _queue_replenisher_intent_key(issue: Mapping[str, Any]) -> str:
    for public_field, typed_key in (
        ("Idempotency Key", "idempotency_key"),
        ("Intent Key", "intent_key"),
        ("Operation", "operation"),
    ):
        value = _queue_replenisher_field(issue, public_field, typed_key)
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    title = str(issue.get("title") or "")
    normalized = _QUEUE_REPLENISHER_INTENT_WORD_RE.sub(" ", title.lower()).strip()
    return " ".join(normalized.split())


def _queue_replenisher_candidate(
    issue: Mapping[str, Any],
) -> RunnerQueueReplenisherCandidate | None:
    number = _queue_replenisher_issue_number(issue)
    if number is None:
        return None
    intent_key = _queue_replenisher_intent_key(issue)
    if not intent_key:
        return None
    dependencies_valid, dependencies = _queue_replenisher_dependency_parse(issue)
    return RunnerQueueReplenisherCandidate(
        issue=dict(issue),
        number=number,
        intent_key=intent_key,
        allowed_files=_queue_replenisher_allowed_files(issue),
        dependencies=dependencies,
        dependencies_valid=dependencies_valid,
    )


def _queue_replenisher_issue_is_discoverable(issue: Mapping[str, Any]) -> bool:
    labels = _issue_label_names(issue)
    if not is_open_task_issue(dict(issue)):
        return False
    if not labels.intersection(QUEUE_REPLENISHER_DISCOVERY_LABELS):
        return False
    if labels & QUEUE_REPLENISHER_TERMINAL_LABELS:
        return False
    if labels & QUEUE_REPLENISHER_NEEDS_OPERATOR_LABELS:
        return False
    if LABEL_RUNNING in labels:
        return False
    schema = _queue_replenisher_schema(issue)
    if schema != "skeleton.runner_task.v1":
        return False
    if not _queue_replenisher_has_explicit_public_safe_boundary(issue):
        return False
    return _queue_replenisher_privacy_block_reason(issue) is None


def _runner_issue_terminal_with_active_labels(issue: Mapping[str, Any]) -> bool:
    labels = _issue_label_names(issue)
    return bool(labels & TERMINAL_RUNNER_LABELS) and bool(labels & ACTIVE_EXECUTION_LABELS)


def _reconcile_terminal_issue_active_labels(issue: Mapping[str, Any]) -> bool:
    number = _queue_replenisher_issue_number(issue)
    if number is None or not _runner_issue_terminal_with_active_labels(issue):
        return False
    labels = _issue_label_names(issue)
    command = ["gh", "issue", "edit", str(number), "--repo", REPO]
    for label in sorted(labels & ACTIVE_EXECUTION_LABELS):
        command.extend(["--remove-label", label])
    code, output = run_command(command)
    if code != 0:
        raise RuntimeError(f"gh issue edit failed:\n{output}")
    return True


def _issue_waiting_dependency_without_ready(issue: Mapping[str, Any]) -> bool:
    labels = _issue_label_names(issue)
    return LABEL_WAITING_DEPENDENCY in labels and LABEL_READY not in labels


def _explicit_dependency_hold_reason(
    issue: Mapping[str, Any],
    *,
    repository: str = REPO,
) -> str | None:
    number = _queue_replenisher_issue_number(issue)
    if number is None:
        return "dependency_current_issue_unresolved"
    body = str(issue.get("body") or "")
    runner_task, task_reason = extract_runner_task(
        body,
        default_repository=repository,
    )
    if task_reason is not None:
        return task_reason if task_reason.startswith("dependency_") else None
    if runner_task is not None:
        if not runner_task.dependencies:
            return "dependency_metadata_missing"
        return runner_dependency_hold_reason(
            number,
            runner_task,
            repository=repository,
        )
    queue_dependencies_valid, queue_dependencies = _queue_replenisher_dependency_parse(
        issue
    )
    if not queue_dependencies_valid:
        return "dependency_malformed"
    if queue_dependencies:
        return runner_dependency_hold_reason(
            number,
            RunnerTask(
                content="",
                dependencies=tuple(
                    RunnerIssueDependency(dependency)
                    for dependency in sorted(queue_dependencies)
                ),
            ),
            repository=repository,
        )
    if not _runner_dependency_field_present(body):
        return "dependency_metadata_missing"
    dependencies, dependency_parse_reason = parse_runner_dependencies(body)
    if dependency_parse_reason is not None:
        return dependency_parse_reason
    if not dependencies:
        return "dependency_metadata_missing"
    return runner_dependency_hold_reason(
        number,
        RunnerTask(content="", dependencies=dependencies),
        repository=repository,
    )


def _release_waiting_dependency_issue(issue: Mapping[str, Any]) -> bool:
    number = _queue_replenisher_issue_number(issue)
    if number is None or not _issue_waiting_dependency_without_ready(issue):
        return False
    if _explicit_dependency_hold_reason(issue) is not None:
        return False
    _promote_queue_replenisher_issue(issue)
    return True


def reconcile_waiting_dependency_issues(limit: int = 50) -> int:
    reconciled = 0
    for issue in _queue_replenisher_issue_list_for_label(LABEL_WAITING_DEPENDENCY):
        if not _issue_waiting_dependency_without_ready(issue):
            continue
        if _release_waiting_dependency_issue(issue):
            reconciled += 1
            if reconciled >= limit:
                return reconciled
    return reconciled


def reconcile_terminal_issues_active_execution_labels(limit: int = 50) -> int:
    reconciled = 0
    seen: set[int] = set()
    for terminal_label in sorted(TERMINAL_RUNNER_LABELS):
        for issue in _queue_replenisher_issue_list_for_label(terminal_label):
            number = _queue_replenisher_issue_number(issue)
            if number is not None:
                if number in seen:
                    continue
                seen.add(number)
            if not _runner_issue_terminal_with_active_labels(issue):
                continue
            _reconcile_terminal_issue_active_labels(issue)
            reconciled += 1
            if reconciled >= limit:
                return reconciled
    return reconciled


@dataclass(frozen=True)
class RunnerQueueReplenishmentSelection:
    selected: tuple[dict[str, Any], ...]
    waiting_dependency: tuple[dict[str, Any], ...]


def _runner_queue_replenishment_selection(
    ready_issues: list[dict[str, Any]],
    candidate_issues: list[dict[str, Any]],
    *,
    target_min_depth: int = QUEUE_REPLENISHER_TARGET_MIN_DEPTH,
    target_max_depth: int = QUEUE_REPLENISHER_TARGET_MAX_DEPTH,
    protected_files: frozenset[str] = frozenset(),
) -> RunnerQueueReplenishmentSelection:
    ready_depth = len(ready_issues)
    target_depth = min(max(target_min_depth, ready_depth), target_max_depth)
    slots = max(0, target_depth - ready_depth)

    done_numbers = {
        number
        for issue in (*ready_issues, *candidate_issues)
        if (number := _queue_replenisher_issue_number(issue)) is not None
        and LABEL_DONE in _issue_label_names(issue)
    }
    used_intents = {
        candidate.intent_key
        for issue in (*ready_issues, *candidate_issues)
        if (
            (LABEL_READY in _issue_label_names(issue))
            or (LABEL_DONE in _issue_label_names(issue))
        )
        and (candidate := _queue_replenisher_candidate(issue)) is not None
    }
    occupied_files: set[str] = set(protected_files)
    for issue in ready_issues:
        occupied_files.update(_queue_replenisher_allowed_files(issue))
    for issue in candidate_issues:
        if LABEL_RUNNING in _issue_label_names(issue):
            occupied_files.update(_queue_replenisher_allowed_files(issue))

    selected: list[RunnerQueueReplenisherCandidate] = []
    waiting_dependency: list[RunnerQueueReplenisherCandidate] = []
    for issue in sorted(
        candidate_issues,
        key=lambda item: _queue_replenisher_issue_number(item) or 0,
    ):
        labels = _issue_label_names(issue)
        if LABEL_READY in labels:
            continue
        if not _queue_replenisher_issue_is_discoverable(issue):
            continue
        candidate = _queue_replenisher_candidate(issue)
        if candidate is None:
            continue
        if not candidate.allowed_files:
            continue
        if candidate.intent_key in used_intents:
            continue
        if candidate.allowed_files & occupied_files:
            continue
        protected_overlap = candidate.allowed_files & _queue_replenisher_protected_files(
            issue
        )
        if protected_overlap:
            continue
        used_intents.add(candidate.intent_key)
        if not candidate.dependencies_valid or candidate.dependencies - done_numbers:
            waiting_dependency.append(candidate)
            continue
        if len(selected) >= slots:
            continue
        selected.append(candidate)
        occupied_files.update(candidate.allowed_files)

    return RunnerQueueReplenishmentSelection(
        selected=tuple(candidate.issue for candidate in selected),
        waiting_dependency=tuple(candidate.issue for candidate in waiting_dependency),
    )


def select_runner_queue_replenishment_targets(
    ready_issues: list[dict[str, Any]],
    candidate_issues: list[dict[str, Any]],
    *,
    target_min_depth: int = QUEUE_REPLENISHER_TARGET_MIN_DEPTH,
    target_max_depth: int = QUEUE_REPLENISHER_TARGET_MAX_DEPTH,
    protected_files: frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    if len(ready_issues) >= target_min_depth:
        return []
    selection = _runner_queue_replenishment_selection(
        ready_issues,
        candidate_issues,
        target_min_depth=target_min_depth,
        target_max_depth=target_max_depth,
        protected_files=protected_files,
    )
    return list(selection.selected)


def _queue_replenisher_issue_list_for_label(label: str) -> list[dict[str, Any]]:
    code, output = run_command(
        [
            "gh",
            "issue",
            "list",
            "--repo",
            REPO,
            "--label",
            label,
            "--state",
            "open",
            "--search",
            "is:issue",
            "--json",
            "number,title,body,state,url,closed,labels",
        ]
    )
    if code != 0:
        if _is_graphql_rate_limit_error(output):
            return _open_issues_for_label_via_rest(label, REPO)
        raise RuntimeError(f"gh issue list failed:\n{output}")
    parsed = json.loads(output or "[]")
    if not isinstance(parsed, list):
        raise RuntimeError("gh issue list returned non-list JSON")
    return [issue for issue in parsed if isinstance(issue, dict)]


def get_queue_replenisher_candidate_issues() -> list[dict[str, Any]]:
    override = _QUEUE_RECOVERY_CANDIDATE_OVERRIDE.get()
    if override is not None:
        return [dict(issue) for issue in override]
    discovered: dict[int, dict[str, Any]] = {}
    unnumbered: list[dict[str, Any]] = []
    for label in QUEUE_REPLENISHER_DISCOVERY_LABELS:
        for issue in _queue_replenisher_issue_list_for_label(label):
            number = _queue_replenisher_issue_number(issue)
            if number is None:
                unnumbered.append(issue)
                continue
            discovered.setdefault(number, issue)
    return [*discovered.values(), *unnumbered]


def get_running_issues() -> list[dict[str, Any]]:
    return _queue_replenisher_issue_list_for_label(LABEL_RUNNING)


def get_run_now_queue_intake_candidate_issues() -> list[dict[str, Any]]:
    discovered: dict[int, dict[str, Any]] = {}
    unnumbered: list[dict[str, Any]] = []
    for issue in _queue_replenisher_issue_list_for_label(LABEL_RUN_NOW):
        labels = _issue_label_names(issue)
        if labels & TERMINAL_RUNNER_LABELS:
            continue
        number = _queue_replenisher_issue_number(issue)
        if number is None:
            unnumbered.append(issue)
            continue
        discovered.setdefault(number, issue)
    return [*discovered.values(), *unnumbered]


def select_run_now_queue_intake_targets(
    ready_issues: list[dict[str, Any]],
    candidate_issues: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for issue in candidate_issues:
        labels = _issue_label_names(issue)
        if LABEL_RUN_NOW not in labels or LABEL_AGENT_TASK not in labels:
            continue
        if labels & TERMINAL_RUNNER_LABELS:
            continue
        if LABEL_READY in labels or LABEL_RUNNING in labels:
            continue
        if LABEL_WAITING_DEPENDENCY in labels:
            continue
        if labels & QUEUE_REPLENISHER_NEEDS_OPERATOR_LABELS:
            continue
        candidates.append(issue)

    maintenance_candidates: list[dict[str, Any]] = []
    generic_candidates: list[dict[str, Any]] = []
    for issue in candidates:
        maintenance_mode, maintenance_task_id = extract_runtime_maintenance_task_id(
            str(issue.get("body") or "")
        )
        if (
            maintenance_mode
            and maintenance_task_id in RUNTIME_MAINTENANCE_TASK_IDS
            and is_open_task_issue(dict(issue))
        ):
            maintenance_candidates.append(issue)
            continue
        generic_candidates.append(issue)

    selection = _runner_queue_replenishment_selection(
        ready_issues,
        generic_candidates,
        target_min_depth=len(ready_issues) + len(generic_candidates),
        target_max_depth=len(ready_issues) + len(generic_candidates),
    )
    generic_selected = list(selection.selected)

    used_intents = {
        intent_key
        for issue in (*ready_issues, *generic_selected)
        if (intent_key := _queue_replenisher_intent_key(issue))
    }
    maintenance_selected: list[dict[str, Any]] = []
    for issue in maintenance_candidates:
        intent_key = _queue_replenisher_intent_key(issue)
        if not intent_key or intent_key in used_intents:
            continue
        used_intents.add(intent_key)
        maintenance_selected.append(issue)

    return [
        issue
        for issue in candidates
        if issue in maintenance_selected or issue in generic_selected
    ]


def _promote_queue_replenisher_issue(issue: Mapping[str, Any]) -> None:
    number = _queue_replenisher_issue_number(issue)
    if number is None:
        return
    labels = _issue_label_names(issue)
    command = [
        "gh",
        "issue",
        "edit",
        str(number),
        "--repo",
        REPO,
    ]
    for label in (QUEUE_REPLENISHER_CANDIDATE_LABEL, LABEL_WAITING_DEPENDENCY):
        if label in labels:
            command.extend(["--remove-label", label])
    command.extend(["--add-label", LABEL_READY])
    code, output = run_command(command)
    if code != 0:
        raise RuntimeError(f"gh issue edit failed:\n{output}")


def _current_replenisher_self_issue_number() -> int | None:
    if _CURRENT_MAINTENANCE_TASK_ID.get() != REPLENISH_RUNNER_QUEUE:
        return None
    return _CURRENT_MAINTENANCE_ISSUE_NUMBER.get()


def _without_current_replenisher_self(
    issues: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    self_issue_number = _current_replenisher_self_issue_number()
    if self_issue_number is None:
        return issues
    return [
        issue
        for issue in issues
        if _queue_replenisher_issue_number(issue) != self_issue_number
    ]


def _route_queue_replenisher_dependency_wait(issue: Mapping[str, Any]) -> None:
    number = _queue_replenisher_issue_number(issue)
    if number is None or LABEL_WAITING_DEPENDENCY in _issue_label_names(issue):
        return
    code, output = run_command(
        [
            "gh",
            "issue",
            "edit",
            str(number),
            "--repo",
            REPO,
            "--add-label",
            LABEL_WAITING_DEPENDENCY,
        ]
    )
    if code != 0:
        raise RuntimeError(f"gh issue edit failed:\n{output}")


def replenish_runner_queue(body: str) -> str:
    task_id = REPLENISH_RUNNER_QUEUE
    metadata = _metadata_before_task(body)
    protected_files = frozenset(
        _body_list_items(metadata, ("Protected Files",)) or ()
    )
    ready_issues = _without_current_replenisher_self(get_ready_issues())
    candidate_issues = _without_current_replenisher_self(
        get_queue_replenisher_candidate_issues()
    )
    selection = _runner_queue_replenishment_selection(
        ready_issues,
        candidate_issues,
        protected_files=protected_files,
    )
    selected = list(selection.selected)
    for issue in selected:
        _promote_queue_replenisher_issue(issue)
    released_waiting = 0
    for issue in selection.waiting_dependency:
        if _release_waiting_dependency_issue(issue):
            released_waiting += 1
        else:
            _route_queue_replenisher_dependency_wait(issue)

    selected_numbers = [
        str(number)
        for issue in selected
        if (number := _queue_replenisher_issue_number(issue)) is not None
    ]
    return _maintenance_report(
        "DONE",
        task_id,
        [
            f"ready_depth_before={len(ready_issues)}",
            f"selected_count={len(selected_numbers)}",
            "selected_issues=" + (",".join(selected_numbers) or "none"),
            f"waiting_dependency_count={len(selection.waiting_dependency)}",
            f"released_waiting_dependency_count={released_waiting}",
            "telegram_notifications=0",
        ],
        "met",
    )


def maybe_replenish_runner_queue_after_completion() -> bool:
    return maybe_recover_idle_runner_queue()


def _autonomous_queue_store_path() -> Path:
    configured = control_recovery_db_path()
    production = production_control_recovery_db_path()
    if configured != production:
        return configured
    try:
        projects = load_runner_project_tree().get("projects")
        matches = [
            Path(project["checkout_path"]).resolve(strict=False)
            for project in (projects.values() if isinstance(projects, dict) else ())
            if isinstance(project, dict)
            and project.get("repo") == REPO
            and isinstance(project.get("checkout_path"), str)
        ]
        if len(matches) == 1 and ROOT.resolve(strict=False) == matches[0]:
            return configured
    except Exception:
        pass
    return ROOT / ".codex" / "control_recovery.sqlite3"


def _autonomous_queue_eligible_snapshot() -> tuple[
    list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]
]:
    ready_issues = get_ready_issues()
    running_issues = get_running_issues()
    if ready_issues or running_issues:
        return ready_issues, running_issues, [], []

    run_now_candidates = [
        issue
        for issue in get_run_now_queue_intake_candidate_issues()
        if LABEL_RUN_NOW in _issue_label_names(issue)
    ]
    if run_now_candidates:
        if any(
            LABEL_RUNNING in _issue_label_names(issue)
            and LABEL_AGENT_TASK in _issue_label_names(issue)
            and not (_issue_label_names(issue) & TERMINAL_RUNNER_LABELS)
            for issue in run_now_candidates
        ):
            return ready_issues, run_now_candidates, run_now_candidates, []
        run_now_eligible = select_run_now_queue_intake_targets(
            ready_issues, run_now_candidates
        )
        if run_now_eligible:
            return ready_issues, running_issues, run_now_candidates, run_now_eligible

    candidate_issues = get_queue_replenisher_candidate_issues()
    if any(
        LABEL_RUNNING in _issue_label_names(issue)
        and LABEL_AGENT_TASK in _issue_label_names(issue)
        and not (_issue_label_names(issue) & TERMINAL_RUNNER_LABELS)
        for issue in candidate_issues
    ):
        return ready_issues, candidate_issues, candidate_issues, []
    eligible = select_runner_queue_replenishment_targets(
        ready_issues, candidate_issues
    )
    return ready_issues, running_issues, candidate_issues, eligible


def _autonomous_queue_stable_packet() -> dict[str, object]:
    return public_safe_failure_packet(
        failure_class=FailureClass.QUEUE_IDLE_WITH_ELIGIBLE_WORK,
        failure_key="control:queue-idle:episode",
        reason_class="QUEUE_IDLE_WITH_ELIGIBLE_WORK",
        task_kind="runner_poll",
        phase="queue_intake",
        capability="queue:label",
        operation="replenish_runner_queue",
    )


def _autonomous_queue_verified_generation(store: RecoveryStore, fingerprint: str) -> str:
    try:
        store.initialize()
        with store._connect() as connection:  # RecoveryStore owns this schema.
            row = connection.execute(
                "SELECT verification_json FROM failure_lessons WHERE fingerprint=?",
                (fingerprint,),
            ).fetchone()
        if row is None:
            return "initial"
        parsed = json.loads(str(row["verification_json"]))
        evidence_ref = parsed.get("evidence_ref") if isinstance(parsed, dict) else None
        if not isinstance(evidence_ref, str) or not evidence_ref:
            return "initial"
        return hashlib.sha256(evidence_ref.encode("utf-8")).hexdigest()[:16]
    except Exception:
        return "initial"


def _autonomous_queue_occurrence_key(
    eligible: list[dict[str, Any]], generation: str
) -> str:
    numbers = sorted(
        number
        for issue in eligible
        if (number := _queue_replenisher_issue_number(issue)) is not None
    )
    source = _QUEUE_RECOVERY_SOURCE.get()
    payload = (
        ",".join(str(number) for number in numbers)
        + "|"
        + generation
        + "|"
        + source
    ).encode("ascii")
    digest = hashlib.sha256(payload).hexdigest()[:20]
    return f"control:queue-idle:{digest}"


def _autonomous_queue_packet(
    eligible: list[dict[str, Any]], store: RecoveryStore
) -> dict[str, object]:
    packet = _autonomous_queue_stable_packet()
    packet["route_id"] = "runner_queue"
    fingerprint = derive_failure_fingerprint(
        packet,
        failure_class=FailureClass.QUEUE_IDLE_WITH_ELIGIBLE_WORK,
    )
    packet["fingerprint"] = fingerprint
    generation = _autonomous_queue_verified_generation(store, fingerprint)
    packet["failure_key"] = _autonomous_queue_occurrence_key(eligible, generation)
    return packet


def _autonomous_queue_blocked_report(reason: str) -> str:
    return _maintenance_report(
        "BLOCKED",
        REPLENISH_RUNNER_QUEUE,
        [f"reason={reason}", "telegram_notifications=0"],
        "not_met",
    )


def _record_autonomous_queue_exception() -> None:
    try:
        store = RecoveryStore(_autonomous_queue_store_path())
        packet = _autonomous_queue_stable_packet()
        packet["route_id"] = "runner_queue"
        packet["failure_key"] = "control:queue-idle:exception"
        packet["reason_class"] = "QUEUE_RECOVERY_EXCEPTION"
        packet["fingerprint"] = derive_failure_fingerprint(
            packet,
            failure_class=FailureClass.QUEUE_IDLE_WITH_ELIGIBLE_WORK,
        )

        def run_action(action_id: str) -> str:
            if action_id != "queue_reactivate":
                return _autonomous_queue_blocked_report(
                    "QUEUE_RECOVERY_ACTION_NOT_ALLOWLISTED"
                )
            return _autonomous_queue_blocked_report("QUEUE_RECOVERY_EXCEPTION")

        execute_recovery_packet(
            packet,
            store=store,
            now=int(time.time()),
            action_executor=run_action,
            canary_executor=None,
        )
    except Exception:
        pass


def _autonomous_queue_replenish_action(expected_key: str, generation: str) -> str:
    ready_before, running_before, candidate_issues, eligible = _autonomous_queue_eligible_snapshot()
    if ready_before:
        return _autonomous_queue_blocked_report("QUEUE_RECOVERY_READY_WORK_PRESENT")
    if running_before:
        return _autonomous_queue_blocked_report("QUEUE_RECOVERY_RUNNING_WORK_PRESENT")
    if not eligible:
        return _autonomous_queue_blocked_report("QUEUE_RECOVERY_NO_ELIGIBLE_WORK")
    if _autonomous_queue_occurrence_key(eligible, generation) != expected_key:
        return _autonomous_queue_blocked_report("QUEUE_RECOVERY_CANDIDATES_CHANGED")

    run_now_selected = bool(eligible) and all(
        LABEL_RUN_NOW in _issue_label_names(issue) for issue in eligible
    )
    if run_now_selected:
        selected = sorted(
            eligible,
            key=lambda issue: _queue_replenisher_issue_number(issue) or 0,
        )[:1]
        try:
            for issue in selected:
                _promote_queue_replenisher_issue(issue)
        except Exception:
            return _autonomous_queue_blocked_report("QUEUE_RECOVERY_EXCEPTION")
        selected_numbers = [
            str(number)
            for issue in selected
            if (number := _queue_replenisher_issue_number(issue)) is not None
        ]
        report = _maintenance_report(
            "DONE",
            REPLENISH_RUNNER_QUEUE,
            [
                f"ready_depth_before={len(ready_before)}",
                f"selected_count={len(selected_numbers)}",
                "selected_issues=" + (",".join(selected_numbers) or "none"),
                "waiting_dependency_count=0",
                "telegram_notifications=0",
            ],
            "met",
        )
    else:
        token = _QUEUE_RECOVERY_CANDIDATE_OVERRIDE.set(candidate_issues)
        try:
            try:
                report = replenish_runner_queue("")
            except Exception:
                return _autonomous_queue_blocked_report("QUEUE_RECOVERY_EXCEPTION")
        finally:
            _QUEUE_RECOVERY_CANDIDATE_OVERRIDE.reset(token)

    ready_after = get_ready_issues()
    if len(ready_after) <= len(ready_before):
        return _autonomous_queue_blocked_report("QUEUE_RECOVERY_NO_PROGRESS")
    if not maintenance_report_is_done(report):
        return _autonomous_queue_blocked_report("QUEUE_RECOVERY_REPORT_NOT_DONE")
    return report


def maybe_recover_idle_runner_queue() -> bool:
    try:
        ready_before, running_before, _candidates, eligible = _autonomous_queue_eligible_snapshot()
        if ready_before or running_before or not eligible:
            return False
        store = RecoveryStore(_autonomous_queue_store_path())
        packet = _autonomous_queue_packet(eligible, store)
        expected_key = str(packet["failure_key"])
        fingerprint = str(packet["fingerprint"])
        generation = _autonomous_queue_verified_generation(store, fingerprint)

        def run_action(action_id: str) -> str:
            if action_id != "queue_reactivate":
                return _autonomous_queue_blocked_report(
                    "QUEUE_RECOVERY_ACTION_NOT_ALLOWLISTED"
                )
            return _autonomous_queue_replenish_action(expected_key, generation)

        receipt = execute_recovery_packet(
            packet,
            store=store,
            now=int(time.time()),
            action_executor=run_action,
            canary_executor=None,
        )
        status = str(receipt.get("status") or "")
        if status == "RECOVERED":
            return bool(get_ready_issues())

        reason = str(receipt.get("reason") or "")
        actions = receipt.get("actions_executed")
        attempted = isinstance(actions, list) and "queue_reactivate" in actions
        if attempted and reason not in {
            "RECOVERY_BACKOFF_ACTIVE",
            "RECOVERY_ALREADY_DONE",
            "RECOVERY_NEEDS_OPERATOR_DURABLE",
        }:
            return True
        return False
    except Exception:
        _record_autonomous_queue_exception()
        return False


def self_heal_run_now_queue_intake() -> int:
    return 1 if maybe_recover_idle_runner_queue() else 0


def _stale_clean_skeleton_worktree_quarantine_metadata(
    body: str,
) -> tuple[StaleCleanSkeletonWorktreeQuarantineRequest | None, str | None]:
    metadata = (body or "").split("```task", 1)[0]
    repository = _body_field(metadata, "Repository")
    if repository is not None and repository != REPO:
        return None, "unsupported_repository"

    listed_ids = _body_list_items(
        metadata, ("Issue Worktrees", "Worktree IDs", "Worktrees")
    )
    if listed_ids is None or not listed_ids:
        return None, "missing_worktree_ids"
    if any(_ISSUE_WORKTREE_ID_RE.fullmatch(item) is None for item in listed_ids):
        return None, "invalid_worktree_ids"
    if len(set(listed_ids)) != len(listed_ids):
        return None, "duplicate_worktree_ids"

    protected_items = _body_list_items(
        metadata, ("Protected IDs", "Protected Worktrees")
    )
    protected_ids = frozenset(protected_items or ())
    if any(_ISSUE_WORKTREE_ID_RE.fullmatch(item) is None for item in protected_ids):
        return None, "invalid_protected_ids"

    return (
        StaleCleanSkeletonWorktreeQuarantineRequest(
            worktree_ids=tuple(listed_ids),
            protected_ids=protected_ids,
        ),
        None,
    )


def _quarantine_issue_worktree_path(worktree_id: str) -> Path:
    return worktree_root() / worktree_id


def _ensure_safe_quarantine_issue_worktree_path(path: str | Path) -> Path:
    root = worktree_root().resolve(strict=False)
    candidate = Path(path).expanduser().resolve(strict=False)
    if root != DEFAULT_WORKTREE_ROOT.resolve(strict=False):
        raise ValueError("quarantine task is restricted to the Skeleton worktree root")
    if candidate == root:
        raise ValueError("issue worktree cannot be the worktree root")
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("issue worktree is outside runner worktree root") from exc
    if (
        candidate.name != Path(path).name
        or _ISSUE_WORKTREE_ID_RE.fullmatch(candidate.name) is None
    ):
        raise ValueError("issue worktree path does not end with an issue id")
    return candidate


def _bounded_quarantine_remove_failed_output(output: str) -> str:
    sanitized = _sanitize_validation_command_output(output)
    if not sanitized:
        return "(no stderr)"
    if len(sanitized) <= QUARANTINE_REMOVE_FAILED_OUTPUT_LIMIT:
        return sanitized
    marker = f"\n{QUARANTINE_REMOVE_FAILED_OUTPUT_TRUNCATED_MARKER}"
    return (
        sanitized[: QUARANTINE_REMOVE_FAILED_OUTPUT_LIMIT - len(marker)].rstrip()
        + marker
    )


def _git_worktree_list_porcelain_registers_path(output: str, path: Path) -> bool:
    expected = str(path)
    for line in (output or "").splitlines():
        if line.startswith("worktree ") and line.removeprefix("worktree ") == expected:
            return True
    return False


def _git_worktree_remove_output_says_not_working_tree(output: str) -> bool:
    return "not a working tree" in (output or "").lower()


def _quarantine_remove_failed_report_lines(
    worktree_id: str,
    worktree_path: Path,
    exit_code: int,
    output: str,
    *,
    action: str = "remove_failed",
    list_code: int | None = None,
    list_output: str | None = None,
) -> list[str]:
    lines = [
        f"worktree={worktree_id} action={action} exit_code={exit_code}",
        "remove_stderr_start",
        _bounded_quarantine_remove_failed_output(output),
        "remove_stderr_end",
    ]
    if list_code is None:
        list_code, list_output = run_command(
            ["git", "worktree", "list", "--porcelain"]
        )
    if list_code == 0:
        registered = _git_worktree_list_porcelain_registers_path(
            list_output or "", worktree_path
        )
        lines.append(f"git_worktree_list_registers_path={str(registered).lower()}")
    else:
        lines.append(f"git_worktree_list_status=failed exit_code={list_code}")
    return lines


def quarantine_stale_clean_skeleton_worktrees(body: str) -> str:
    task_id = QUARANTINE_STALE_CLEAN_SKELETON_WORKTREES
    request, reason = _stale_clean_skeleton_worktree_quarantine_metadata(body)
    if reason is not None:
        return _maintenance_report("BLOCKED", task_id, [f"reason={reason}"], "not_met")
    assert request is not None

    status_lines = [
        f"repository={REPO}",
        f"worktree_root={worktree_root()}",
        f"listed_worktrees_count={len(request.worktree_ids)}",
        f"protected_worktrees_count={len(request.protected_ids)}",
    ]
    removed_count = 0
    skipped_count = 0
    for worktree_id in request.worktree_ids:
        status_lines.append(f"worktree_id={worktree_id}")
        if worktree_id in request.protected_ids:
            skipped_count += 1
            status_lines.append(
                f"worktree={worktree_id} action=skipped reason=protected"
            )
            continue

        try:
            worktree_path = _ensure_safe_quarantine_issue_worktree_path(
                _quarantine_issue_worktree_path(worktree_id)
            )
        except ValueError:
            skipped_count += 1
            status_lines.append(
                f"worktree={worktree_id} action=skipped reason=unsafe_path"
            )
            continue

        if not worktree_path.exists():
            skipped_count += 1
            status_lines.append(f"worktree={worktree_id} action=skipped reason=missing")
            continue
        if not (worktree_path / ".git").exists():
            skipped_count += 1
            status_lines.append(
                f"worktree={worktree_id} action=skipped reason=git_missing"
            )
            continue

        code, output = run_command(
            ["git", "remote", "get-url", "origin"], cwd=worktree_path
        )
        if code != 0:
            skipped_count += 1
            status_lines.append(
                f"worktree={worktree_id} action=skipped reason=origin_read_failed"
            )
            continue
        if not _remote_url_matches_project_repo(output, REPO):
            skipped_count += 1
            status_lines.append(
                f"worktree={worktree_id} action=skipped reason=wrong_remote"
            )
            continue

        code, output = run_command(["git", "status", "--porcelain"], cwd=worktree_path)
        if code != 0:
            skipped_count += 1
            status_lines.append(
                f"worktree={worktree_id} action=skipped reason=status_read_failed"
            )
            continue
        if output.strip():
            skipped_count += 1
            status_lines.append(f"worktree={worktree_id} action=skipped reason=dirty")
            continue

        code, output = run_command(["git", "worktree", "remove", str(worktree_path)])
        if code != 0:
            registered = None
            list_code, list_output = run_command(
                ["git", "worktree", "list", "--porcelain"]
            )
            if list_code == 0:
                registered = _git_worktree_list_porcelain_registers_path(
                    list_output, worktree_path
                )
            if (
                registered is False
                and _git_worktree_remove_output_says_not_working_tree(output)
            ):
                skipped_count += 1
                status_lines.extend(
                    _quarantine_remove_failed_report_lines(
                        worktree_id,
                        worktree_path,
                        code,
                        output,
                        action="skipped_unregistered",
                        list_code=list_code,
                        list_output=list_output,
                    )
                )
                continue
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [
                    *status_lines,
                    *_quarantine_remove_failed_report_lines(
                        worktree_id,
                        worktree_path,
                        code,
                        output,
                        list_code=list_code,
                        list_output=list_output,
                    ),
                ],
                "not_met",
            )
        removed_count += 1
        status_lines.append(f"worktree={worktree_id} action=removed")

    status_lines.extend(
        (
            f"removed_worktrees_count={removed_count}",
            f"skipped_worktrees_count={skipped_count}",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _is_ignored_issue_publish_untracked_path(path: str) -> bool:
    return _is_approved_runner_codex_metadata_untracked_path(path)


def _issue_worktree_publish_existing_pr_url(
    request: IssueWorktreePublishInspectionRequest,
    worktree_path: Path,
    *,
    verified_base_sha: str | None = None,
) -> IssueWorktreePublishExistingPrLookup:
    json_fields = (
        "number,url,state,isDraft,baseRefName,baseRefOid,headRefName,headRefOid,"
        "headRepository,headRepositoryOwner,files"
    )
    code, output = run_command(
        [
            "gh",
            "pr",
            "list",
            "--repo",
            request.repository,
            "--head",
            request.expected_branch,
            "--state",
            "open",
            "--json",
            json_fields,
            "--jq",
            ".[0] // {}",
        ],
        cwd=worktree_path,
    )
    if code != 0:
        if request.target_project_route:
            ls_code, ls_output = run_command(
                [
                    "git",
                    "ls-remote",
                    "--heads",
                    "origin",
                    f"refs/heads/{request.expected_branch}",
                ],
                cwd=worktree_path,
            )
            remote_head = _issue_worktree_publish_exact_remote_branch_head(
                request, ls_code, ls_output
            )
            if remote_head == "":
                return IssueWorktreePublishExistingPrLookup(
                    pr_url=None, reason="existing_pr_not_found"
                )
            if remote_head is not None:
                try:
                    return _issue_worktree_publish_existing_pr_from_target_rest(
                        request, worktree_path, remote_head, verified_base_sha
                    )
                except (RuntimeError, json.JSONDecodeError):
                    pass
        return IssueWorktreePublishExistingPrLookup(
            pr_url=None, reason="existing_pr_lookup_unavailable"
        )
    try:
        parsed = json.loads(output or "{}")
    except json.JSONDecodeError:
        pr_url = output.strip()
        if pr_url and _PUBLIC_GITHUB_PR_URL_RE.fullmatch(pr_url) is not None:
            return IssueWorktreePublishExistingPrLookup(
                pr_url=pr_url, reason="existing_pr_found"
            )
        return IssueWorktreePublishExistingPrLookup(
            pr_url=None, reason="existing_pr_lookup_unavailable"
        )
    if not isinstance(parsed, dict):
        return IssueWorktreePublishExistingPrLookup(
            pr_url=None, reason="existing_pr_lookup_unavailable"
        )
    if not parsed:
        return IssueWorktreePublishExistingPrLookup(
            pr_url=None, reason="existing_pr_not_found"
        )
    pr_url = str(parsed.get("url") or "")
    if pr_url and _PUBLIC_GITHUB_PR_URL_RE.fullmatch(pr_url) is None:
        return IssueWorktreePublishExistingPrLookup(
            pr_url=None, reason="existing_pr_lookup_unavailable"
        )
    if pr_url:
        return IssueWorktreePublishExistingPrLookup(
            pr_url=pr_url, reason="existing_pr_found", pr_state=parsed
        )
    return IssueWorktreePublishExistingPrLookup(
        pr_url=None, reason="existing_pr_lookup_unavailable"
    )


def _issue_worktree_publish_exact_remote_branch_head(
    request: IssueWorktreePublishInspectionRequest,
    ls_code: int,
    ls_output: str,
) -> str | None:
    if ls_code != 0:
        return None
    if ls_output == "":
        return ""
    lines = _git_status_path_lines(ls_output)
    expected_ref = f"refs/heads/{request.expected_branch}"
    if len(lines) != 1:
        return None
    parts = lines[0].split()
    if len(parts) != 2 or parts[1] != expected_ref:
        return None
    sha = parts[0].lower()
    if _HEAD_SHA_RE.fullmatch(sha) is None:
        return None
    return sha


def _issue_worktree_publish_existing_pr_from_target_rest(
    request: IssueWorktreePublishInspectionRequest,
    worktree_path: Path,
    remote_head_sha: str,
    verified_base_sha: str | None,
) -> IssueWorktreePublishExistingPrLookup:
    if request.target_project_route is not True:
        raise RuntimeError("target-project existing PR REST fallback not allowed")
    if request.repository not in ALLOWED_TARGET_REPOSITORIES:
        raise RuntimeError("target-project REST repository not allowed")
    owner, _repo_name = request.repository.split("/", 1)
    query = urllib.parse.urlencode(
        {
            "state": "open",
            "head": f"{owner}:{request.expected_branch}",
            "base": request.base_branch,
            "per_page": "2",
        }
    )
    code, output = run_command(
        [
            "gh",
            "api",
            "--method",
            "GET",
            f"repos/{request.repository}/pulls?{query}",
        ],
        cwd=worktree_path,
    )
    if code != 0:
        raise RuntimeError("target-project REST PR list failed")
    parsed = json.loads(output or "[]")
    if not isinstance(parsed, list) or len(parsed) != 1:
        raise RuntimeError("target-project REST PR list ambiguous")
    candidate = parsed[0]
    if not isinstance(candidate, dict):
        raise RuntimeError("target-project REST PR list item malformed")
    pr_url = candidate.get("html_url")
    if not isinstance(pr_url, str) or _PUBLIC_GITHUB_PR_URL_RE.fullmatch(pr_url) is None:
        raise RuntimeError("target-project REST PR URL malformed")
    if extract_pr_repository(pr_url) != request.repository:
        raise RuntimeError("target-project REST PR URL repository mismatch")
    if candidate.get("number") != extract_pr_number(pr_url):
        raise RuntimeError("target-project REST PR list number mismatch")
    if verified_base_sha is None:
        raise RuntimeError("target-project REST verified base SHA unavailable")

    code, output = run_command(["git", "rev-parse", "HEAD"], cwd=worktree_path)
    if code != 0:
        raise RuntimeError("target-project local branch head read failed")
    head_lines = _git_status_path_lines(output)
    local_head_sha = head_lines[0].lower() if len(head_lines) == 1 else ""
    if local_head_sha != remote_head_sha or _HEAD_SHA_RE.fullmatch(local_head_sha) is None:
        raise RuntimeError("target-project local and remote branch head mismatch")

    pr_state = _target_project_publish_rest_pr_state(
        request, worktree_path, pr_url
    )
    reason = _issue_worktree_publish_pr_block_reason(
        request,
        pr_state,
        verified_base_sha=verified_base_sha,
        expected_head_sha=remote_head_sha,
    )
    if reason is not None:
        raise RuntimeError(f"target-project REST PR validation failed: {reason}")
    if pr_state.get("number") != extract_pr_number(pr_url):
        raise RuntimeError("target-project REST PR number mismatch")
    return IssueWorktreePublishExistingPrLookup(
        pr_url=pr_url,
        reason="existing_pr_found",
        pr_state=pr_state,
    )


def _issue_worktree_publish_pr_state(
    request: IssueWorktreePublishInspectionRequest, worktree_path: Path
) -> dict[str, Any]:
    code, output = run_command(
        [
            "gh",
            "pr",
            "view",
            request.expected_branch,
            "--repo",
            request.repository,
            "--json",
            (
                "number,url,state,isDraft,baseRefName,baseRefOid,headRefName,headRefOid,"
                "headRepository,headRepositoryOwner,files"
            ),
        ],
        cwd=worktree_path,
    )
    if code != 0:
        raise RuntimeError("gh pr view failed")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("gh pr view returned non-object JSON")
    return parsed


def _target_project_publish_rest_pr_state(
    request: IssueWorktreePublishInspectionRequest,
    worktree_path: Path,
    pr_url: str,
) -> dict[str, Any]:
    if request.target_project_route is not True:
        raise RuntimeError("target-project REST fallback not allowed")
    if request.repository not in ALLOWED_TARGET_REPOSITORIES:
        raise RuntimeError("target-project REST repository not allowed")
    if extract_pr_repository(pr_url) != request.repository:
        raise RuntimeError("target-project REST PR URL repository mismatch")
    pr_number = extract_pr_number(pr_url)
    if pr_number is None:
        raise RuntimeError("target-project REST PR URL malformed")

    code, output = run_command(
        ["gh", "api", "--method", "GET", f"repos/{request.repository}/pulls/{pr_number}"],
        cwd=worktree_path,
    )
    if code != 0:
        raise RuntimeError("target-project REST PR read failed")
    pr_payload = json.loads(output or "{}")
    if not isinstance(pr_payload, dict):
        raise RuntimeError("target-project REST PR response malformed")

    code, output = run_command(
        [
            "gh",
            "api",
            "--method",
            "GET",
            f"repos/{request.repository}/pulls/{pr_number}/files?per_page=100&page=1",
        ],
        cwd=worktree_path,
    )
    if code != 0:
        raise RuntimeError("target-project REST files read failed")
    file_payload = json.loads(output or "[]")
    if not isinstance(file_payload, list) or len(file_payload) >= 100:
        raise RuntimeError("target-project REST files response malformed")

    base = pr_payload.get("base")
    head = pr_payload.get("head")
    if not isinstance(base, dict) or not isinstance(head, dict):
        raise RuntimeError("target-project REST PR response missing refs")
    base_repo = _registered_worktree_overlay_rest_repository_name(base.get("repo"))
    head_repo = _registered_worktree_overlay_rest_repository_name(head.get("repo"))
    html_url = pr_payload.get("html_url")
    if (
        pr_payload.get("number") != pr_number
        or base_repo != request.repository
        or head_repo != request.repository
        or not isinstance(html_url, str)
        or html_url.rstrip("/") != pr_url.rstrip("/")
        or _PUBLIC_GITHUB_PR_URL_RE.fullmatch(html_url) is None
    ):
        raise RuntimeError("target-project REST PR identity mismatch")

    files: list[dict[str, str]] = []
    seen_paths: set[str] = set()
    for item in file_payload:
        if not isinstance(item, dict):
            raise RuntimeError("target-project REST file item malformed")
        filename = item.get("filename")
        if not isinstance(filename, str) or not _safe_issue_publish_file_path(filename):
            raise RuntimeError("target-project REST file path malformed")
        if filename in seen_paths:
            raise RuntimeError("target-project REST duplicate file path")
        seen_paths.add(filename)
        files.append({"path": filename})

    owner, name = request.repository.split("/", 1)
    return {
        "number": pr_number,
        "url": html_url,
        "state": str(pr_payload.get("state") or "").upper(),
        "isDraft": pr_payload.get("draft"),
        "baseRefName": base.get("ref"),
        "baseRefOid": str(base.get("sha") or "").lower(),
        "headRefName": head.get("ref"),
        "headRefOid": str(head.get("sha") or "").lower(),
        "headRepository": {
            "nameWithOwner": request.repository,
            "owner": {"login": owner},
            "name": name,
        },
        "headRepositoryOwner": {"login": owner},
        "files": files,
    }


def _issue_worktree_publish_post_create_pr_state(
    request: IssueWorktreePublishInspectionRequest,
    worktree_path: Path,
    pr_url: str,
) -> tuple[dict[str, Any], str]:
    try:
        return _issue_worktree_publish_pr_state(request, worktree_path), "gh"
    except (RuntimeError, json.JSONDecodeError):
        return _target_project_publish_rest_pr_state(
            request, worktree_path, pr_url
        ), "target_project_rest"


def _issue_worktree_publish_pr_block_reason(
    request: IssueWorktreePublishInspectionRequest,
    pr_state: dict[str, Any],
    *,
    verified_base_sha: str,
    expected_head_sha: str | None = None,
    post_push: bool = False,
) -> str | None:
    prefix = "post_push_" if post_push else ""
    if str(pr_state.get("state") or "").upper() != "OPEN":
        return f"{prefix}pr_not_open"
    if pr_state.get("isDraft") is not True:
        return f"{prefix}pr_not_draft"
    if pr_state.get("baseRefName") != request.base_branch:
        return f"{prefix}pr_base_mismatch"
    base_sha = str(pr_state.get("baseRefOid") or "").lower()
    if base_sha != verified_base_sha:
        return f"{prefix}pr_base_sha_mismatch"
    if _head_repository_name_with_owner(pr_state) != request.repository:
        return f"{prefix}pr_head_repository_mismatch"
    if pr_state.get("headRefName") != request.expected_branch:
        return f"{prefix}pr_head_branch_mismatch"
    if expected_head_sha is not None:
        head_sha = str(pr_state.get("headRefOid") or "").lower()
        if head_sha != expected_head_sha:
            return f"{prefix}pr_head_sha_mismatch"
    if _existing_pr_publish_pr_url(pr_state) is None:
        return f"{prefix}pr_url_unavailable"
    return None


def _issue_worktree_publish_target_existing_pr_binding_reason(
    body: str,
    request: IssueWorktreePublishInspectionRequest,
    pr_state: dict[str, Any],
    *,
    verified_base_sha: str,
) -> tuple[str | None, int | None, str | None, str | None]:
    declared_pr = _declared_existing_pr_number(body)
    declared_head_sha = _declared_existing_pr_expected_head_sha(body)
    declared_head_branch = _declared_existing_pr_expected_head_branch(body)
    if declared_pr is None:
        return "existing_pr_binding_missing", None, None, None
    if declared_head_sha is None:
        return "existing_pr_head_sha_binding_missing", None, None, None
    if declared_head_branch is None:
        return "existing_pr_head_branch_binding_missing", None, None, None
    if declared_head_branch != request.expected_branch:
        return "existing_pr_declared_branch_mismatch", None, None, None
    if pr_state.get("number") != declared_pr:
        return "existing_pr_number_mismatch", None, None, None
    pr_reason = _issue_worktree_publish_pr_block_reason(
        request,
        pr_state,
        verified_base_sha=verified_base_sha,
        expected_head_sha=declared_head_sha,
    )
    if pr_reason is not None:
        return f"existing_{pr_reason}", None, None, None
    return None, declared_pr, declared_head_sha, declared_head_branch


def _issue_worktree_publish_pr_number_state(
    request: IssueWorktreeCrossBranchExistingPrRequest, worktree_path: Path
) -> dict[str, Any]:
    code, output = run_command(
        [
            "gh",
            "pr",
            "view",
            str(request.pr_number),
            "--repo",
            request.repository,
            "--json",
            (
                "number,url,state,isDraft,baseRefName,baseRefOid,headRefName,"
                "headRefOid,headRepository,headRepositoryOwner,files"
            ),
        ],
        cwd=worktree_path,
    )
    if code != 0:
        raise RuntimeError("gh pr view failed")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("gh pr view returned non-object JSON")
    return parsed


def _issue_worktree_publish_cross_branch_public_rest_pr_state(
    request: IssueWorktreeCrossBranchExistingPrRequest,
) -> dict[str, Any]:
    if not _public_skeleton_rest_allowed(request.repository, request.pr_number):
        raise RuntimeError("cross-branch REST fallback not allowed")
    return _public_skeleton_rest_pr_state(
        repository=request.repository,
        pr_number=request.pr_number,
    )


def _issue_worktree_publish_pr_number_state_with_fallback(
    request: IssueWorktreeCrossBranchExistingPrRequest, worktree_path: Path
) -> tuple[dict[str, Any], str]:
    try:
        return _issue_worktree_publish_pr_number_state(request, worktree_path), "gh"
    except (RuntimeError, json.JSONDecodeError):
        return (
            _issue_worktree_publish_cross_branch_public_rest_pr_state(request),
            "public_rest",
        )


def _issue_worktree_cross_branch_pr_block_reason(
    request: IssueWorktreeCrossBranchExistingPrRequest,
    pr_state: dict[str, Any],
    *,
    expected_head_sha: str | None,
    post_push: bool = False,
) -> str | None:
    prefix = "post_push_" if post_push else ""
    if pr_state.get("number") != request.pr_number:
        return f"{prefix}pr_number_mismatch"
    if str(pr_state.get("state") or "").upper() != "OPEN":
        return f"{prefix}pr_not_open"
    if request.draft_pr and pr_state.get("isDraft") is not True:
        return f"{prefix}pr_not_draft"
    if pr_state.get("baseRefName") != request.base_branch:
        return f"{prefix}pr_base_mismatch"
    if _head_repository_name_with_owner(pr_state) != request.repository:
        return f"{prefix}pr_head_repository_mismatch"
    if pr_state.get("headRefName") != request.output_branch:
        return f"{prefix}pr_head_branch_mismatch"
    if expected_head_sha is not None:
        head_sha = str(pr_state.get("headRefOid") or "").lower()
        if head_sha != expected_head_sha:
            return f"{prefix}pr_head_sha_mismatch"
    if _existing_pr_publish_pr_url(pr_state) is None:
        return f"{prefix}pr_url_unavailable"
    return None


def _issue_worktree_publish_fetch_and_verify_base(
    request: IssueWorktreePublishInspectionRequest,
    worktree_path: Path,
) -> tuple[str | None, str | None]:
    outputs: list[str] = []
    code, result = _fetch_and_verify_target_base(
        cwd=worktree_path,
        base=request.base_branch,
        base_sha=request.base_sha,
        outputs=outputs,
    )
    if code != 0:
        return None, result or "fetch_base_failed"
    assert result is not None
    return result, None


def _issue_worktree_publish_dual_branch_override_metadata(
    metadata: str,
    *,
    source_issue: int,
    output_branch: str,
) -> bool:
    raw_override = _body_field(metadata, "Publish Override")
    if raw_override is None:
        return False
    try:
        override = json.loads(raw_override)
    except json.JSONDecodeError:
        return False
    if not isinstance(override, dict):
        return False
    source_branch = override.get("source_worktree_branch")
    return (
        isinstance(source_branch, str)
        and _safe_issue_publish_branch_name(source_branch)
        and source_branch == f"runner/issue-{source_issue}"
        and override.get("output_branch") == output_branch
    )


def _issue_worktree_publish_override_result(
    metadata: str, request: IssueWorktreePublishInspectionRequest
) -> tuple[str, str | None]:
    raw_override = _body_field(metadata, "Publish Override")
    if raw_override is None:
        return "publish_override_missing", None
    try:
        override = json.loads(raw_override)
    except json.JSONDecodeError:
        return "publish_override_malformed", None
    if not isinstance(override, dict):
        return "publish_override_malformed", None
    expected_keys = {
        "action",
        "target_repository",
        "source_issue",
        "output_branch",
        "base_branch",
        "allowed_files",
        "draft_pr",
    }
    if set(override) != expected_keys:
        return "publish_override_malformed", None
    allowed_files = override.get("allowed_files")
    if (
        override.get("action") != PUBLISH_EXISTING_ISSUE_WORKTREE
        or override.get("target_repository") != request.repository
        or override.get("source_issue") != request.source_issue
        or override.get("output_branch") != request.expected_branch
        or override.get("base_branch") != request.base_branch
        or override.get("draft_pr") is not True
        or not isinstance(allowed_files, list)
        or not all(isinstance(path, str) for path in allowed_files)
        or any(not _safe_issue_publish_file_path(path) for path in allowed_files)
        or len(set(allowed_files)) != len(allowed_files)
        or set(allowed_files) != set(request.allowed_files)
    ):
        return "publish_override_scope_mismatch", None
    return "publish_override_valid", one_time_override_hash(override)


def _issue_worktree_publish_cross_branch_request(
    body: str,
    metadata: str,
    request: IssueWorktreePublishInspectionRequest,
) -> tuple[IssueWorktreeCrossBranchExistingPrRequest | None, str | None]:
    raw_override = _body_field(metadata, "Publish Override")
    if raw_override is None:
        return None, None
    try:
        override = json.loads(raw_override)
    except json.JSONDecodeError:
        return None, "publish_override_malformed"
    if not isinstance(override, dict):
        return None, "publish_override_malformed"
    if "source_worktree_branch" not in override:
        return None, None
    expected_keys = {
        "action",
        "target_repository",
        "source_issue",
        "source_worktree_branch",
        "output_branch",
        "base_branch",
        "allowed_files",
        "draft_pr",
    }
    if set(override) != expected_keys:
        return None, "publish_override_malformed"
    allowed_files = override.get("allowed_files")
    source_worktree_branch = override.get("source_worktree_branch")
    output_branch = override.get("output_branch")
    if (
        override.get("action") != PUBLISH_EXISTING_ISSUE_WORKTREE
        or override.get("target_repository") != request.repository
        or override.get("source_issue") != request.source_issue
        or not isinstance(source_worktree_branch, str)
        or not _safe_issue_publish_branch_name(source_worktree_branch)
        or source_worktree_branch != f"runner/issue-{request.source_issue}"
        or not isinstance(output_branch, str)
        or not _safe_issue_publish_branch_name(output_branch)
        or output_branch != request.expected_branch
        or output_branch == source_worktree_branch
        or override.get("base_branch") != request.base_branch
        or not _safe_target_base_branch_name(request.base_branch)
        or override.get("draft_pr") is not request.draft_pr
        or request.draft_pr is not True
        or not isinstance(allowed_files, list)
        or not all(isinstance(path, str) for path in allowed_files)
        or any(not _safe_issue_publish_file_path(path) for path in allowed_files)
        or len(set(allowed_files)) != len(allowed_files)
        or set(allowed_files) != set(request.allowed_files)
    ):
        return None, "publish_override_scope_mismatch"
    pr_number = _declared_existing_pr_number(body)
    if pr_number is None:
        return None, "missing_existing_pr_number"
    expected_head_sha = _declared_existing_pr_expected_head_sha(body)
    return (
        IssueWorktreeCrossBranchExistingPrRequest(
            repository=request.repository,
            source_issue=request.source_issue,
            source_worktree_branch=source_worktree_branch,
            output_branch=output_branch,
            base_branch=request.base_branch,
            draft_pr=request.draft_pr,
            pr_number=pr_number,
            expected_pr_head_sha=expected_head_sha,
            allowed_files=request.allowed_files,
            override_hash=one_time_override_hash(override),
        ),
        None,
    )


def _issue_worktree_publish_copy_retained_files(
    source_path: Path, output_path: Path, files: tuple[str, ...]
) -> str | None:
    source_root = source_path.resolve(strict=False)
    output_root = output_path.resolve(strict=False)
    for relative_path in files:
        source_file = (source_path / relative_path).resolve(strict=False)
        output_file = (output_path / relative_path).resolve(strict=False)
        try:
            source_file.relative_to(source_root)
            output_file.relative_to(output_root)
        except ValueError:
            return "unsafe_source_file"
        try:
            source_stat = source_file.lstat()
        except OSError:
            return "unsafe_source_file"
        if not stat.S_ISREG(source_stat.st_mode) or stat.S_ISLNK(source_stat.st_mode):
            return "unsafe_source_file"
        output_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_file, output_file)
    return None


def _issue_worktree_publish_cross_branch_existing_pr(
    task_id: str,
    request: IssueWorktreeCrossBranchExistingPrRequest,
    source_path: Path,
    status_lines: list[str],
) -> str:
    try:
        pr_state, pr_metadata_source = _issue_worktree_publish_pr_number_state_with_fallback(
            request, source_path
        )
    except (RuntimeError, json.JSONDecodeError):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_pr_metadata status=failed"],
            "not_met",
        )
    expected_pre_head = request.expected_pr_head_sha or str(
        pr_state.get("headRefOid") or ""
    ).lower()
    if request.expected_pr_head_sha is not None:
        status_lines.append(f"expected_existing_pr_head_sha={request.expected_pr_head_sha}")
    pr_reason = _issue_worktree_cross_branch_pr_block_reason(
        request, pr_state, expected_head_sha=expected_pre_head
    )
    pre_push_pr_files = _existing_pr_publish_file_paths(pr_state)
    if pr_reason is not None:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, f"reason={pr_reason}"], "not_met"
        )
    if _HEAD_SHA_RE.fullmatch(expected_pre_head) is None:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=pr_head_sha_mismatch"], "not_met"
        )
    pr_url = _existing_pr_publish_pr_url(pr_state)
    assert pr_url is not None
    status_lines.extend(
        (
            "step=read_pr_metadata status=done",
            f"pr_metadata_source={pr_metadata_source}",
            f"pull_request={request.pr_number}",
            f"existing_pr_url={pr_url}",
            f"pre_push_pr_changed_files_count={len(pre_push_pr_files)}",
            f"existing_pr_head_sha={expected_pre_head}",
        )
    )

    code, output = run_command(["git", "branch", "--show-current"], cwd=source_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_current_branch status=failed"], "not_met"
        )
    current_branch_lines = _git_status_path_lines(output)
    current_branch = current_branch_lines[0] if current_branch_lines else ""
    status_lines.append(f"current_branch={current_branch}")
    if current_branch != request.source_worktree_branch:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=source_branch_mismatch"], "not_met"
        )

    code, output = run_command(["git", "remote", "get-url", "origin"], cwd=source_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_origin_remote status=failed"], "not_met"
        )
    if not _remote_url_matches_project_repo(output, request.repository):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=origin_remote_mismatch"], "not_met"
        )

    code, output = run_command(["git", "diff", "--name-only", "HEAD", "--"], cwd=source_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_changed_tracked_files status=failed"], "not_met"
        )
    changed_tracked_files = _git_status_path_lines(output)
    if not all(_safe_issue_publish_file_path(path) for path in changed_tracked_files):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=changed_tracked_file_path_unsafe"], "not_met"
        )
    code, output = run_command(["git", "ls-files", "--others", "--exclude-standard"], cwd=source_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_untracked_files status=failed"], "not_met"
        )
    untracked_files = _git_status_path_lines(output)
    if not all(
        _safe_issue_publish_file_path(path)
        or _is_ignored_issue_publish_untracked_path(path)
        for path in untracked_files
    ):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=untracked_file_path_unsafe"], "not_met"
        )
    unexpected_untracked_files = [
        path
        for path in untracked_files
        if not _is_ignored_issue_publish_untracked_path(path)
        and path not in request.allowed_files
    ]
    allowed_untracked_files = [
        path
        for path in untracked_files
        if not _is_ignored_issue_publish_untracked_path(path)
        and path in request.allowed_files
    ]
    if unexpected_untracked_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=unexpected_untracked_files"], "not_met"
        )
    validated_files = tuple(
        dict.fromkeys([*changed_tracked_files, *allowed_untracked_files])
    )
    if not validated_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=no_publishable_changes"], "not_met"
        )
    if not set(validated_files) <= request.allowed_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=changed_files_outside_allowlist"], "not_met"
        )
    status_lines.extend(
        (
            f"changed_tracked_files_count={len(changed_tracked_files)}",
            f"allowed_untracked_files_count={len(allowed_untracked_files)}",
            f"validated_publish_files_count={len(validated_files)}",
        )
    )

    packet = RegisteredWorktreeOverlayPacket(
        packet_id="publish_existing_issue_worktree_cross_branch",
        source_issue=request.source_issue,
        source_branch=request.source_worktree_branch,
        pr_number=request.pr_number,
        target_branch=request.output_branch,
        target_head_sha=expected_pre_head,
        allowed_files=tuple(sorted(request.allowed_files)),
    )
    specs, source_file_reason = _registered_worktree_overlay_source_specs(
        packet,
        source_path,
        tuple(changed_tracked_files),
        tuple(allowed_untracked_files),
    )
    if source_file_reason is not None:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, f"reason={source_file_reason}"], "not_met"
        )
    assert specs is not None
    whitespace_reason = _registered_worktree_overlay_validate_tracked_whitespace(
        source_path, specs
    )
    if whitespace_reason is not None:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, f"reason={whitespace_reason}"], "not_met"
        )

    with tempfile.TemporaryDirectory(prefix="runner-publish-existing-") as temp_dir:
        output_path = Path(temp_dir) / "output"
        output_worktree_added = False
        try:
            code, _output = run_command(
                ["git", "worktree", "add", "--detach", str(output_path), expected_pre_head],
                cwd=source_path,
            )
            if code != 0:
                return _maintenance_report(
                    "BLOCKED", task_id, [*status_lines, "reason=temporary_worktree_failed"], "not_met"
                )
            output_worktree_added = True
            copy_reason = _issue_worktree_publish_copy_retained_files(
                source_path, output_path, validated_files
            )
            if copy_reason is not None:
                return _maintenance_report(
                    "BLOCKED", task_id, [*status_lines, f"reason={copy_reason}"], "not_met"
                )
            code, _output = run_command(
                ["git", "diff", "--check", "--", *validated_files], cwd=output_path
            )
            if code != 0:
                return _maintenance_report(
                    "BLOCKED", task_id, [*status_lines, "reason=diff_check_failed"], "not_met"
                )
            code, _output = run_command(["git", "add", "--", *validated_files], cwd=output_path)
            if code != 0:
                return _maintenance_report(
                    "BLOCKED", task_id, [*status_lines, "reason=staging_failed"], "not_met"
                )
            code, _output = run_command(
                ["git", "diff", "--quiet", "--cached", "--", *validated_files],
                cwd=output_path,
            )
            if code == 0:
                pushed_head_sha = expected_pre_head
                status_lines.append("step=publication_idempotent status=done")
            elif code == 1:
                code, _output = run_command(
                    [
                        "git",
                        "commit",
                        "-m",
                        f"Publish issue #{request.source_issue} worktree to existing PR",
                    ],
                    cwd=output_path,
                )
                if code != 0:
                    return _maintenance_report(
                        "BLOCKED", task_id, [*status_lines, "reason=commit_failed"], "not_met"
                    )
                code, output = run_command(["git", "rev-parse", "HEAD"], cwd=output_path)
                if code != 0:
                    return _maintenance_report(
                        "BLOCKED", task_id, [*status_lines, "step=read_post_commit_head status=failed"], "not_met"
                    )
                head_lines = _git_status_path_lines(output)
                pushed_head_sha = head_lines[0].lower() if head_lines else ""
                if (
                    _HEAD_SHA_RE.fullmatch(pushed_head_sha) is None
                    or pushed_head_sha == expected_pre_head
                ):
                    return _maintenance_report(
                        "BLOCKED",
                        task_id,
                        [*status_lines, "reason=post_commit_head_invalid_or_unchanged"],
                        "not_met",
                    )
                code, _output = run_command(
                    [
                        "git",
                        "push",
                        "origin",
                        f"HEAD:refs/heads/{request.output_branch}",
                    ],
                    cwd=output_path,
                )
                if code != 0:
                    return _maintenance_report(
                        "BLOCKED", task_id, [*status_lines, "reason=push_failed"], "not_met"
                    )
                status_lines.append("step=push_expected_pr_branch status=done")
            else:
                return _maintenance_report(
                    "BLOCKED", task_id, [*status_lines, "reason=staged_diff_failed"], "not_met"
                )
        finally:
            if output_worktree_added:
                run_command(["git", "worktree", "remove", str(output_path)], cwd=source_path)

    try:
        (
            post_push_pr_state,
            post_push_pr_metadata_source,
        ) = _issue_worktree_publish_pr_number_state_with_fallback(request, source_path)
    except (RuntimeError, json.JSONDecodeError):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=post_push_read_pr_metadata status=failed"],
            "not_met",
        )
    post_reason = _issue_worktree_cross_branch_pr_block_reason(
        request,
        post_push_pr_state,
        expected_head_sha=pushed_head_sha,
        post_push=True,
    )
    if post_reason is not None:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, f"reason={post_reason}"], "not_met"
        )
    post_push_pr_files = _existing_pr_publish_file_paths(post_push_pr_state)
    if not post_push_pr_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=post_push_pr_files_missing"], "not_met"
        )
    if not pre_push_pr_files <= post_push_pr_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=pre_existing_pr_files_missing"], "not_met"
        )
    new_pr_files = post_push_pr_files - pre_push_pr_files
    if not new_pr_files <= request.allowed_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=new_pr_files_outside_allowlist"], "not_met"
        )
    if not set(validated_files) <= post_push_pr_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=validated_publish_files_missing"], "not_met"
        )
    status_lines.extend(
        (
            "step=post_push_read_pr_metadata status=done",
            f"post_push_pr_metadata_source={post_push_pr_metadata_source}",
            f"pushed_head_sha={pushed_head_sha}",
            f"post_push_pr_changed_files_count={len(post_push_pr_files)}",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _issue_worktree_publish_remote_branch_absent(
    request: IssueWorktreePublishInspectionRequest, worktree_path: Path
) -> bool:
    code, output = run_command(
        [
            "git",
            "ls-remote",
            "--heads",
            "origin",
            f"refs/heads/{request.expected_branch}",
        ],
        cwd=worktree_path,
    )
    return code == 0 and not output.strip()


def _issue_worktree_publish_pr_url(
    request: IssueWorktreePublishInspectionRequest, worktree_path: Path
) -> tuple[str | None, str | None]:
    command = [
        "gh",
        "pr",
        "create",
        "--repo",
        request.repository,
        "--base",
        request.base_branch,
        "--head",
        request.expected_branch,
        "--title",
        request.pr_title,
        "--body",
        f"Automated Runner publish task from issue #{request.source_issue}.",
    ]
    if request.draft_pr:
        command.append("--draft")
    code, output = run_command(command, cwd=worktree_path)
    if code != 0:
        return None, "create_pr_failed"
    pr_url = output.strip()
    if _PUBLIC_GITHUB_PR_URL_RE.fullmatch(pr_url) is None:
        return None, "create_pr_failed"
    return pr_url, None


_CONTAINER_VALIDATION_PUBLISH_ALLOWED_METADATA_FIELDS = frozenset(
    (
        "Mode",
        "Maintenance Task ID",
        "Repository",
        "Source Issue",
        "Expected Source Branch",
        "Base Branch",
        "Output Branch",
        "Draft PR",
        "Approval Reference",
        "Operator Approval",
    )
)


def _container_validation_publish_metadata(
    body: str,
) -> tuple[ContainerValidationWorktreePublishRequest | None, str | None]:
    metadata = _metadata_before_task(body)
    fields = _metadata_field_names(metadata)
    if not fields <= _CONTAINER_VALIDATION_PUBLISH_ALLOWED_METADATA_FIELDS:
        return None, "unsupported_metadata_field"

    mode = _body_field(metadata, "Mode")
    maintenance_task_id = _body_field(metadata, "Maintenance Task ID")
    repository = _body_field(metadata, "Repository")
    source_issue = _body_field(metadata, "Source Issue")
    expected_source_branch = _body_field(metadata, "Expected Source Branch")
    base_branch = _body_field(metadata, "Base Branch")
    output_branch = _body_field(metadata, "Output Branch")
    draft_pr, draft_pr_reason = _issue_publish_bool_field(metadata, "Draft PR")
    operator_approval = _body_field(metadata, "Operator Approval")

    if mode != RUNTIME_MAINTENANCE_MODE:
        return None, "invalid_mode"
    if maintenance_task_id != PUBLISH_CONTAINER_VALIDATION_WORKTREE:
        return None, "unsupported_maintenance_task_id"
    if repository != REPO:
        return None, "unsupported_repository"
    if source_issue != str(CONTAINER_VALIDATION_SOURCE_ISSUE):
        return None, "unsupported_source_issue"
    if expected_source_branch != CONTAINER_VALIDATION_BRANCH:
        return None, "unsupported_expected_source_branch"
    if base_branch != CONTAINER_VALIDATION_BASE_BRANCH:
        return None, "unsupported_base_branch"
    if output_branch != CONTAINER_VALIDATION_BRANCH:
        return None, "unsupported_output_branch"
    if draft_pr_reason is not None:
        return None, draft_pr_reason
    if draft_pr is not True:
        return None, "draft_pr_required"
    if operator_approval != PUBLISH_CONTAINER_VALIDATION_WORKTREE:
        return None, "missing_operator_approval"

    return (
        ContainerValidationWorktreePublishRequest(
            repository=repository,
            source_issue=CONTAINER_VALIDATION_SOURCE_ISSUE,
            expected_source_branch=CONTAINER_VALIDATION_BRANCH,
            base_branch=CONTAINER_VALIDATION_BASE_BRANCH,
            output_branch=CONTAINER_VALIDATION_BRANCH,
            draft_pr=True,
            operator_approval=operator_approval,
        ),
        None,
    )


def _container_validation_registered_project() -> dict[str, Any]:
    project_tree = load_runner_project_tree()
    projects = project_tree.get("projects") if isinstance(project_tree, dict) else None
    project = projects.get("skeleton") if isinstance(projects, dict) else None
    if not isinstance(project, dict):
        raise ValueError("registered Skeleton project is missing")
    if project.get("repo") != REPO or project.get("public") is not True:
        raise ValueError("registered Skeleton project metadata mismatch")
    if not isinstance(project.get("worktree_root"), str):
        raise ValueError("registered Skeleton worktree root is missing")
    return project


def _container_validation_worktree_path() -> Path:
    project = _container_validation_registered_project()
    return Path(project["worktree_root"]) / CONTAINER_VALIDATION_WORKTREE_ID


def _ensure_safe_container_validation_worktree_path(path: Path) -> Path:
    project = _container_validation_registered_project()
    root = Path(project["worktree_root"]).resolve(strict=False)
    candidate = path.resolve(strict=False)
    if candidate.name != CONTAINER_VALIDATION_WORKTREE_ID:
        raise ValueError("container validation worktree id mismatch")
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("container validation worktree outside registered root") from exc
    return candidate


def _safe_container_validation_status_path(path: str) -> bool:
    relative_path = Path(path)
    return (
        path == path.strip()
        and path != ""
        and not relative_path.is_absolute()
        and ".." not in relative_path.parts
        and "\\" not in path
    )


def _container_validation_existing_prs(
    request: ContainerValidationWorktreePublishRequest, worktree_path: Path
) -> list[dict[str, Any]]:
    code, output = run_command(
        [
            "gh",
            "pr",
            "list",
            "--repo",
            request.repository,
            "--head",
            request.output_branch,
            "--state",
            "open",
            "--json",
            (
                "number,state,isDraft,baseRefName,headRefName,headRefOid,"
                "headRepository,headRepositoryOwner,url"
            ),
        ],
        cwd=worktree_path,
    )
    if code != 0:
        raise RuntimeError("gh pr list failed")
    parsed = json.loads(output or "[]")
    if not isinstance(parsed, list) or not all(
        isinstance(item, dict) for item in parsed
    ):
        raise RuntimeError("gh pr list returned malformed JSON")
    return parsed


def _container_validation_pr_block_reason(
    request: ContainerValidationWorktreePublishRequest,
    pr_state: dict[str, Any],
    pushed_head_sha: str,
) -> str | None:
    if str(pr_state.get("state") or "").upper() != "OPEN":
        return "existing_pr_not_open"
    if pr_state.get("isDraft") is not True:
        return "existing_pr_not_draft"
    if pr_state.get("baseRefName") != request.base_branch:
        return "existing_pr_base_mismatch"
    if _head_repository_name_with_owner(pr_state) != request.repository:
        return "existing_pr_head_repository_mismatch"
    if pr_state.get("headRefName") != request.output_branch:
        return "existing_pr_head_branch_mismatch"
    if str(pr_state.get("headRefOid") or "").lower() != pushed_head_sha:
        return "existing_pr_head_sha_mismatch"
    if _existing_pr_publish_pr_url(pr_state) is None:
        return "existing_pr_url_unavailable"
    return None


def _container_validation_create_pr_url(
    request: ContainerValidationWorktreePublishRequest, worktree_path: Path
) -> tuple[str | None, str | None]:
    code, output = run_command(
        [
            "gh",
            "pr",
            "create",
            "--repo",
            request.repository,
            "--base",
            request.base_branch,
            "--head",
            request.output_branch,
            "--title",
            "Publish container package validation workflow",
            "--body",
            "Automated Runner publish task for retained issue #1667.",
            "--draft",
        ],
        cwd=worktree_path,
    )
    if code != 0:
        return None, "create_pr_failed"
    pr_url = output.strip()
    if _PUBLIC_GITHUB_PR_URL_RE.fullmatch(pr_url) is None:
        return None, "create_pr_failed"
    return pr_url, None


def publish_container_validation_worktree(body: str) -> str:
    task_id = PUBLISH_CONTAINER_VALIDATION_WORKTREE
    request, reason = _container_validation_publish_metadata(body)
    if reason is not None:
        return _maintenance_report("NEEDS_OPERATOR", task_id, [f"reason={reason}"], "not_met")
    assert request is not None

    status_lines = [
        f"repository={request.repository}",
        f"source_issue={request.source_issue}",
        f"expected_source_branch={request.expected_source_branch}",
        f"base_branch={request.base_branch}",
        f"expected_branch={request.output_branch}",
        f"draft_pr={str(request.draft_pr).lower()}",
        f"allowed_files_count={len(CONTAINER_VALIDATION_PUBLISH_FILES)}",
    ]
    try:
        worktree_path = _ensure_safe_container_validation_worktree_path(
            _container_validation_worktree_path()
        )
    except (KeyError, ValueError):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=issue_worktree_path_unsafe"],
            "not_met",
        )

    status_lines.append(f"issue_worktree_id={CONTAINER_VALIDATION_WORKTREE_ID}")
    if not worktree_path.exists():
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=issue_worktree_missing"], "not_met"
        )
    if not (worktree_path / ".git").exists():
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=issue_worktree_git_missing"], "not_met"
        )
    missing_files = [
        path for path in CONTAINER_VALIDATION_PUBLISH_FILES if not (worktree_path / path).exists()
    ]
    if missing_files:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"missing_file={missing_files[0]}", "reason=static_file_missing"],
            "not_met",
        )

    code, output = run_command(["git", "branch", "--show-current"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_current_branch status=failed"], "not_met"
        )
    current_branch_lines = _git_status_path_lines(output)
    current_branch = current_branch_lines[0] if current_branch_lines else ""
    status_lines.extend(("step=read_current_branch status=done", f"current_branch={current_branch}"))
    if current_branch != request.expected_source_branch:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=source_branch_mismatch"], "not_met"
        )

    code, output = run_command(["git", "remote", "get-url", "origin"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_origin_remote status=failed"], "not_met"
        )
    if not _remote_url_matches_project_repo(output, request.repository):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=origin_remote_mismatch"], "not_met"
        )

    code, output = run_command(["git", "diff", "--name-only", "HEAD", "--"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_changed_tracked_files status=failed"], "not_met"
        )
    changed_tracked_files = _git_status_path_lines(output)
    if not all(_safe_container_validation_status_path(path) for path in changed_tracked_files):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=changed_tracked_file_path_unsafe"], "not_met"
        )

    code, output = run_command(
        ["git", "ls-files", "--others", "--exclude-standard"], cwd=worktree_path
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_untracked_files status=failed"], "not_met"
        )
    untracked_files = _git_status_path_lines(output)
    if not all(_safe_container_validation_status_path(path) for path in untracked_files):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=untracked_file_path_unsafe"], "not_met"
        )
    static_files = set(CONTAINER_VALIDATION_PUBLISH_FILES)
    unexpected_tracked_files = [
        path for path in changed_tracked_files if path not in static_files
    ]
    unexpected_untracked_files = [
        path
        for path in untracked_files
        if not _is_ignored_issue_publish_untracked_path(path)
        and path not in static_files
    ]
    if unexpected_tracked_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=changed_files_outside_static_set"], "not_met"
        )
    if unexpected_untracked_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=unexpected_untracked_files"], "not_met"
        )
    allowed_untracked_files = [
        path
        for path in untracked_files
        if not _is_ignored_issue_publish_untracked_path(path)
        and path in static_files
    ]
    validated_publish_files = [*changed_tracked_files, *allowed_untracked_files]
    status_lines.extend(
        (
            f"changed_tracked_files_count={len(changed_tracked_files)}",
            f"allowed_untracked_files_count={len(allowed_untracked_files)}",
            f"validated_publish_files_count={len(validated_publish_files)}",
        )
    )

    code, _output = run_command(
        [
            "git",
            "diff",
            "--quiet",
            f"{request.base_branch}...HEAD",
            "--",
            *CONTAINER_VALIDATION_PUBLISH_FILES,
        ],
        cwd=worktree_path,
    )
    if code == 0 and not allowed_untracked_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=no_publishable_changes"], "not_met"
        )
    if code not in {0, 1}:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_branch_diff status=failed"], "not_met"
        )

    code, _output = run_command(
        ["git", "diff", "--check", "--", *CONTAINER_VALIDATION_PUBLISH_FILES],
        cwd=worktree_path,
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=diff_check_failed"], "not_met"
        )
    code, _output = run_command(
        ["git", "add", "--", *CONTAINER_VALIDATION_PUBLISH_FILES], cwd=worktree_path
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=staging_failed"], "not_met"
        )
    code, _output = run_command(
        ["git", "commit", "-m", "Publish container package validation workflow"],
        cwd=worktree_path,
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=commit_failed"], "not_met"
        )
    code, output = run_command(["git", "rev-parse", "HEAD"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_post_commit_head status=failed"], "not_met"
        )
    pushed_head_lines = _git_status_path_lines(output)
    pushed_head_sha = pushed_head_lines[0].lower() if pushed_head_lines else ""
    if _HEAD_SHA_RE.fullmatch(pushed_head_sha) is None:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=post_commit_head_invalid"], "not_met"
        )
    status_lines.append(f"pushed_head_sha={pushed_head_sha}")

    push_ref = f"refs/heads/{request.output_branch}:refs/heads/{request.output_branch}"
    code, _output = run_command(["git", "push", "origin", push_ref], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=push_failed"], "not_met"
        )

    try:
        existing_prs = _container_validation_existing_prs(request, worktree_path)
    except (RuntimeError, json.JSONDecodeError):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_existing_pr status=failed"], "not_met"
        )
    if len(existing_prs) > 1:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=multiple_existing_prs"], "not_met"
        )
    if len(existing_prs) == 1:
        pr_state = existing_prs[0]
        pr_reason = _container_validation_pr_block_reason(
            request, pr_state, pushed_head_sha
        )
        if pr_reason is not None:
            return _maintenance_report(
                "BLOCKED", task_id, [*status_lines, f"reason={pr_reason}"], "not_met"
            )
        pr_url = _existing_pr_publish_pr_url(pr_state)
        assert pr_url is not None
        status_lines.extend(
            (
                "step=read_existing_pr status=done",
                f"post_push_pr_changed_files_count={len(CONTAINER_VALIDATION_PUBLISH_FILES)}",
                f"pr_url={pr_url}",
            )
        )
        return _maintenance_report("DONE", task_id, status_lines, "met")

    pr_url, pr_reason = _container_validation_create_pr_url(request, worktree_path)
    if pr_reason is not None:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, f"step=create_draft_pr status=failed reason={pr_reason}"], "not_met"
        )
    assert pr_url is not None
    status_lines.extend(
        (
            "step=read_existing_pr status=done",
            "step=create_draft_pr status=done",
            f"post_push_pr_changed_files_count={len(CONTAINER_VALIDATION_PUBLISH_FILES)}",
            f"pr_url={pr_url}",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _existing_pr_publish_pr_state(
    request: IssueWorktreeExistingPrPublishRequest, worktree_path: Path
) -> dict[str, Any]:
    code, output = run_command(
        [
            "gh",
            "pr",
            "view",
            str(request.pr_number),
            "--repo",
            request.repository,
            "--json",
            (
                "number,state,isDraft,baseRefName,headRefName,headRefOid,"
                "headRepository,headRepositoryOwner,url,files"
            ),
        ],
        cwd=worktree_path,
    )
    if code != 0:
        raise RuntimeError("gh pr view failed")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("gh pr view returned non-object JSON")
    return parsed


def _existing_pr_publish_file_paths(pr_state: dict[str, Any]) -> frozenset[str]:
    files = pr_state.get("files")
    if not isinstance(files, list):
        return frozenset()
    paths: set[str] = set()
    for file_info in files:
        if not isinstance(file_info, dict):
            continue
        path = file_info.get("path")
        if not isinstance(path, str):
            path = file_info.get("filename")
        if isinstance(path, str):
            paths.add(path)
    return frozenset(paths)


def _existing_pr_publish_pr_url(pr_state: dict[str, Any]) -> str | None:
    url = pr_state.get("url")
    if isinstance(url, str) and _PUBLIC_GITHUB_PR_URL_RE.fullmatch(url) is not None:
        return url
    return None


def _existing_pr_publish_block_reason(
    request: IssueWorktreeExistingPrPublishRequest, pr_state: dict[str, Any]
) -> str | None:
    if pr_state.get("number") != request.pr_number:
        return "pr_number_mismatch"
    if str(pr_state.get("state") or "").upper() != "OPEN":
        return "pr_not_open"
    if pr_state.get("isDraft") is not True:
        return "pr_not_draft"
    if pr_state.get("baseRefName") != "main":
        return "pr_base_mismatch"
    if _head_repository_name_with_owner(pr_state) != request.repository:
        return "pr_head_repository_mismatch"
    if pr_state.get("headRefName") != request.expected_pr_head_branch:
        return "pr_head_branch_mismatch"
    head_sha = str(pr_state.get("headRefOid") or "").lower()
    if head_sha != request.expected_pr_head_sha:
        return "pr_head_sha_mismatch"
    if _existing_pr_publish_pr_url(pr_state) is None:
        return "pr_url_unavailable"
    return None


def _existing_pr_publish_post_push_block_reason(
    request: IssueWorktreeExistingPrPublishRequest,
    pr_state: dict[str, Any],
    pushed_head_sha: str,
) -> str | None:
    if pr_state.get("number") != request.pr_number:
        return "post_push_pr_number_mismatch"
    if str(pr_state.get("state") or "").upper() != "OPEN":
        return "post_push_pr_not_open"
    if pr_state.get("isDraft") is not True:
        return "post_push_pr_not_draft"
    if pr_state.get("baseRefName") != "main":
        return "post_push_pr_base_mismatch"
    if _head_repository_name_with_owner(pr_state) != request.repository:
        return "post_push_pr_head_repository_mismatch"
    if pr_state.get("headRefName") != request.expected_pr_head_branch:
        return "post_push_pr_head_branch_mismatch"
    head_sha = str(pr_state.get("headRefOid") or "").lower()
    if head_sha != pushed_head_sha:
        return "post_push_pr_head_sha_mismatch"
    if _existing_pr_publish_pr_url(pr_state) is None:
        return "post_push_pr_url_unavailable"
    return None


def _existing_pr_publish_post_push_state_with_exact_head(
    request: IssueWorktreeExistingPrPublishRequest,
    worktree_path: Path,
    pushed_head_sha: str,
) -> tuple[dict[str, Any] | None, str | None, int]:
    pr_state: dict[str, Any] | None = None
    for attempt in range(1, POST_PUSH_PR_HEAD_PROPAGATION_MAX_ATTEMPTS + 1):
        try:
            pr_state = _existing_pr_publish_pr_state(request, worktree_path)
        except (RuntimeError, json.JSONDecodeError):
            return None, "post_push_read_pr_metadata_failed", attempt
        reason = _existing_pr_publish_post_push_block_reason(
            request, pr_state, pushed_head_sha
        )
        if reason is None:
            return pr_state, None, attempt
        if reason != "post_push_pr_head_sha_mismatch":
            return pr_state, reason, attempt
        if attempt < POST_PUSH_PR_HEAD_PROPAGATION_MAX_ATTEMPTS:
            time.sleep(POST_PUSH_PR_HEAD_PROPAGATION_BACKOFF_SECONDS)
    return (
        pr_state,
        "post_push_pr_head_sha_mismatch",
        POST_PUSH_PR_HEAD_PROPAGATION_MAX_ATTEMPTS,
    )


def _registered_worktree_overlay_metadata(
    body: str,
) -> tuple[RegisteredWorktreeOverlayRequest | None, str | None]:
    metadata = _metadata_before_task(body)
    fields = _metadata_field_names(metadata)
    required_fields = _REGISTERED_WORKTREE_OVERLAY_ALLOWED_METADATA_FIELDS - {
        "Approval Reference"
    }
    if (
        not required_fields <= fields
        or not fields <= _REGISTERED_WORKTREE_OVERLAY_ALLOWED_METADATA_FIELDS
    ):
        return None, "unsupported_metadata_field"
    if _body_field(metadata, "Mode") != RUNTIME_MAINTENANCE_MODE:
        return None, "invalid_mode"
    if _body_field(metadata, "Maintenance Task ID") != OVERLAY_REGISTERED_WORKTREE_TO_EXISTING_PR:
        return None, "unsupported_maintenance_task_id"
    packet_id = _body_field(metadata, "Recovery Packet")
    packet = REGISTERED_WORKTREE_OVERLAY_PACKETS.get(packet_id or "")
    if packet is None:
        return None, "unknown_recovery_packet"
    operator_approval = _body_field(metadata, "Operator Approval")
    if operator_approval != OVERLAY_REGISTERED_WORKTREE_TO_EXISTING_PR:
        return None, "missing_operator_approval"
    return RegisteredWorktreeOverlayRequest(packet=packet, operator_approval=operator_approval), None


def _registered_skeleton_worktree_root() -> Path:
    project_tree = load_runner_project_tree()
    projects = project_tree.get("projects") if isinstance(project_tree, dict) else None
    project = projects.get("skeleton") if isinstance(projects, dict) else None
    if not isinstance(project, dict):
        raise ValueError("registered Skeleton project is missing")
    if project.get("repo") != REPO or project.get("public") is not True:
        raise ValueError("registered Skeleton project metadata mismatch")
    if not isinstance(project.get("worktree_root"), str):
        raise ValueError("registered Skeleton worktree root is missing")
    return Path(project["worktree_root"])


def _registered_worktree_overlay_source_path(
    packet: RegisteredWorktreeOverlayPacket,
) -> Path:
    root = _registered_skeleton_worktree_root().resolve(strict=False)
    candidate = (root / f"issue-{packet.source_issue}").resolve(strict=False)
    if candidate == root or candidate.name != f"issue-{packet.source_issue}":
        raise ValueError("registered source worktree path mismatch")
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("registered source worktree outside root") from exc
    return candidate


def _git_with_temporary_index(command: list[str], cwd: Path, index_path: Path) -> tuple[int, str]:
    environment = dict(os.environ)
    environment["GIT_INDEX_FILE"] = str(index_path)
    token = _RUN_COMMAND_ENV_OVERRIDE.set(environment)
    try:
        return run_command(command, cwd=cwd)
    finally:
        _RUN_COMMAND_ENV_OVERRIDE.reset(token)


def _git_changed_files_between(
    base_sha: str, head_sha: str, cwd: Path
) -> tuple[int, frozenset[str]]:
    code, output = run_command(
        ["git", "diff", "--name-only", base_sha, head_sha, "--"], cwd=cwd
    )
    if code != 0:
        return code, frozenset()
    return 0, frozenset(_git_status_path_lines(output))


def _registered_worktree_overlay_pr_state(
    request: IssueWorktreeExistingPrPublishRequest, worktree_path: Path
) -> dict[str, Any]:
    code, output = run_command(
        [
            "gh",
            "pr",
            "view",
            str(request.pr_number),
            "--repo",
            request.repository,
            "--json",
            (
                "number,state,isDraft,baseRefName,baseRefOid,headRefName,headRefOid,"
                "headRepository,headRepositoryOwner,url,files"
            ),
        ],
        cwd=worktree_path,
    )
    if code != 0 and 'Unknown JSON field: "baseRefOid"' in output:
        # gh 2.45 lacks this pr-view field; GraphQL supports it. Read identity
        # twice so the separately obtained base cannot hide a concurrent change.
        fields = ("number,state,isDraft,baseRefName,headRefName,headRefOid,"
                  "headRepository,headRepositoryOwner,url,files")
        command = ["gh", "pr", "view", str(request.pr_number), "--repo",
                   request.repository, "--json", fields]
        code, output = run_command(command, cwd=worktree_path, timeout=30)
        if code or len(output) > 1_048_576:
            raise RuntimeError("gh compatible PR read failed")
        identity = json.loads(output)
        owner, name = request.repository.split("/", 1)
        query = ("query($owner:String!,$name:String!,$number:Int!){"
                 "repository(owner:$owner,name:$name){pullRequest(number:$number){"
                 "number url state isDraft baseRefName baseRefOid headRefName headRefOid"
                 " headRepository{nameWithOwner} headRepositoryOwner{login}}}}")
        code, output = run_command(
            ["gh", "api", "graphql", "-f", "query=" + query,
             "-f", "owner=" + owner, "-f", "name=" + name,
             "-F", "number=" + str(request.pr_number)],
            cwd=worktree_path, timeout=30)
        if code or len(output) > 65_536:
            raise RuntimeError("gh GraphQL PR read failed")
        envelope = json.loads(output)
        if not isinstance(envelope, dict) or envelope.get("errors"):
            raise RuntimeError("gh GraphQL PR errors")
        graphql = envelope.get("data")
        for key in ("repository", "pullRequest"):
            graphql = graphql.get(key) if isinstance(graphql, dict) else None
        if not isinstance(identity, dict) or not isinstance(graphql, dict):
            raise RuntimeError("gh PR identity missing")
        for field in ("number", "url", "state", "isDraft", "baseRefName",
                      "headRefName", "headRefOid"):
            if field not in graphql or graphql[field] != identity.get(field):
                raise RuntimeError("gh PR identity changed")
        # gh pr view exposes {name, id} plus a separate owner object;
        # GraphQL exposes nameWithOwner. Compare typed names, never node IDs
        # or a repository name inferred from the runner's global REPO.
        for state in (identity, graphql):
            repository = state.get("headRepository")
            repository_owner = state.get("headRepositoryOwner")
            if (not isinstance(repository_owner, dict)
                    or not isinstance(repository_owner.get("login"), str)
                    or repository_owner["login"] != owner):
                raise RuntimeError("gh PR owner mismatch")
            if not isinstance(repository, dict):
                raise RuntimeError("gh PR repository mismatch")
            if "nameWithOwner" in repository:
                repository_name = repository["nameWithOwner"]
            else:
                repo_name = repository.get("name")
                repository_name = (f"{repository_owner['login']}/{repo_name}"
                                   if isinstance(repo_name, str) else None)
            if (not isinstance(repository_name, str)
                    or repository_name != request.repository):
                raise RuntimeError("gh PR repository mismatch")
        base = graphql.get("baseRefOid")
        if not isinstance(base, str) or _HEAD_SHA_RE.fullmatch(base) is None:
            raise RuntimeError("gh PR base missing")
        code, output = run_command(command, cwd=worktree_path, timeout=30)
        if code or len(output) > 1_048_576 or json.loads(output) != identity:
            raise RuntimeError("gh PR identity changed")
        return {**identity, "baseRefOid": base}
    if code != 0:
        raise RuntimeError("gh pr view failed")
    if len(output) > 1_048_576:
        raise RuntimeError("gh PR response too large")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("gh pr view returned non-object JSON")
    return parsed


def _registered_worktree_overlay_pr_state_shape_valid(
    pr_state: dict[str, Any], *, strict_values: bool = False
) -> bool:
    if not isinstance(pr_state.get("number"), int):
        return False
    if str(pr_state.get("state") or "").upper() not in {"OPEN", "CLOSED", "MERGED"}:
        return False
    if not isinstance(pr_state.get("isDraft"), bool):
        return False
    for field in ("baseRefName", "baseRefOid", "headRefName", "headRefOid", "url"):
        if not isinstance(pr_state.get(field), str):
            return False
    if strict_values:
        if _HEAD_SHA_RE.fullmatch(pr_state["baseRefOid"]) is None:
            return False
        if _HEAD_SHA_RE.fullmatch(pr_state["headRefOid"]) is None:
            return False
    if _head_repository_name_with_owner(pr_state) is None:
        return False
    if strict_values and _existing_pr_publish_pr_url(pr_state) is None:
        return False
    files = pr_state.get("files")
    if not isinstance(files, list):
        return False
    for file_info in files:
        if not isinstance(file_info, dict):
            return False
        path = file_info.get("path")
        if not isinstance(path, str):
            path = file_info.get("filename")
        if not isinstance(path, str):
            return False
        if strict_values and not _safe_issue_publish_file_path(path):
            return False
    return True


class _RegisteredOverlayNoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


def _registered_worktree_overlay_rest_allowed(packet: RegisteredWorktreeOverlayPacket) -> bool:
    if packet.packet_id not in REGISTERED_WORKTREE_OVERLAY_PACKETS:
        return False
    if REGISTERED_WORKTREE_OVERLAY_PACKETS[packet.packet_id] != packet:
        return False
    if REPO != _REGISTERED_OVERLAY_PUBLIC_REST_REPO:
        return False
    project_tree = load_runner_project_tree()
    projects = project_tree.get("projects") if isinstance(project_tree, dict) else None
    project = projects.get("skeleton") if isinstance(projects, dict) else None
    return isinstance(project, dict) and project.get("repo") == REPO and project.get("public") is True


def _public_skeleton_rest_allowed(repository: str, pr_number: int) -> bool:
    if repository != _REGISTERED_OVERLAY_PUBLIC_REST_REPO:
        return False
    if REPO != _REGISTERED_OVERLAY_PUBLIC_REST_REPO:
        return False
    if not isinstance(pr_number, int) or pr_number <= 0:
        return False
    project_tree = load_runner_project_tree()
    projects = project_tree.get("projects") if isinstance(project_tree, dict) else None
    project = projects.get("skeleton") if isinstance(projects, dict) else None
    return isinstance(project, dict) and project.get("repo") == REPO and project.get("public") is True


def _registered_worktree_overlay_rest_path(pr_number: int, *, page: int | None = None) -> str:
    path = f"/repos/{_REGISTERED_OVERLAY_PUBLIC_REST_REPO}/pulls/{pr_number}"
    if page is not None:
        path = f"{path}/files?per_page=100&page={page}"
    return path


def _registered_worktree_overlay_rest_url_allowed(url: str, pr_number: int) -> bool:
    parsed = urllib.parse.urlparse(url)
    path_prefix = _registered_worktree_overlay_rest_path(pr_number)
    files_prefix = f"{path_prefix}/files"
    if parsed.scheme != "https" or parsed.hostname != _REGISTERED_OVERLAY_PUBLIC_REST_HOST:
        return False
    if parsed.path == path_prefix and parsed.query == "":
        return True
    if parsed.path != files_prefix:
        return False
    query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    return set(query) == {"per_page", "page"} and query["per_page"] == ["100"] and len(query["page"]) == 1 and re.fullmatch(r"[1-9]\d*", query["page"][0]) is not None


def _registered_worktree_overlay_fetch_public_rest_json(
    path: str, pr_number: int, byte_cap: int
) -> tuple[object, Mapping[str, str]]:
    url = f"https://{_REGISTERED_OVERLAY_PUBLIC_REST_HOST}{path}"
    if not _registered_worktree_overlay_rest_url_allowed(url, pr_number):
        raise RuntimeError("registered overlay REST path outside boundary")
    request = urllib.request.Request(url, headers=_REGISTERED_OVERLAY_PUBLIC_REST_HEADERS)
    opener = urllib.request.build_opener(_RegisteredOverlayNoRedirectHandler)
    try:
        with opener.open(
            request, timeout=_REGISTERED_OVERLAY_PUBLIC_REST_TIMEOUT_SECONDS
        ) as response:
            final_url = response.geturl()
            if not _registered_worktree_overlay_rest_url_allowed(final_url, pr_number):
                raise RuntimeError("registered overlay REST final URL outside boundary")
            status = getattr(response, "status", response.getcode())
            if not isinstance(status, int) or status < 200 or status >= 300:
                raise RuntimeError("registered overlay REST non-2xx response")
            data = response.read(byte_cap + 1)
            if len(data) > byte_cap:
                raise RuntimeError("registered overlay REST response too large")
            try:
                parsed = json.loads(data.decode("utf-8") or "null")
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RuntimeError("registered overlay REST malformed JSON") from exc
            return parsed, response.headers
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, socket.timeout) as exc:
        raise RuntimeError("registered overlay REST request failed") from exc


def _registered_worktree_overlay_rest_repository_name(repository: object) -> str | None:
    if not isinstance(repository, dict):
        return None
    full_name = repository.get("full_name")
    if isinstance(full_name, str) and full_name:
        return full_name
    owner = repository.get("owner")
    name = repository.get("name")
    login = owner.get("login") if isinstance(owner, dict) else None
    if isinstance(login, str) and isinstance(name, str) and login and name:
        return f"{login}/{name}"
    return None


def _registered_worktree_overlay_rest_pr_url_allowed(url: str, pr_number: int) -> bool:
    return url.rstrip("/") == f"https://github.com/{_REGISTERED_OVERLAY_PUBLIC_REST_REPO}/pull/{pr_number}"


def _registered_worktree_overlay_files_from_rest(pr_number: int) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    seen_paths: set[str] = set()
    for page in range(1, _REGISTERED_OVERLAY_PUBLIC_REST_FILE_PAGE_CAP + 1):
        payload, headers = _registered_worktree_overlay_fetch_public_rest_json(
            _registered_worktree_overlay_rest_path(pr_number, page=page),
            pr_number,
            _REGISTERED_OVERLAY_PUBLIC_REST_FILES_BYTES,
        )
        if not isinstance(payload, list):
            raise RuntimeError("registered overlay REST files response malformed")
        for item in payload:
            if not isinstance(item, dict):
                raise RuntimeError("registered overlay REST file item malformed")
            filename = item.get("filename")
            if not isinstance(filename, str) or not _safe_issue_publish_file_path(filename):
                raise RuntimeError("registered overlay REST file path malformed")
            if filename in seen_paths:
                raise RuntimeError("registered overlay REST duplicate file path")
            seen_paths.add(filename)
            files.append({"path": filename})
            if len(files) > _REGISTERED_OVERLAY_PUBLIC_REST_FILE_COUNT_CAP:
                raise RuntimeError("registered overlay REST file count exceeded")
        link = headers.get("Link", "")
        if len(payload) < 100:
            if 'rel="next"' in link:
                raise RuntimeError("registered overlay REST inconsistent pagination")
            return files
        if 'rel="next"' not in link:
            raise RuntimeError("registered overlay REST missing pagination data")
    raise RuntimeError("registered overlay REST pagination exceeded")


def _public_skeleton_rest_pr_state(
    *,
    repository: str,
    pr_number: int,
) -> dict[str, Any]:
    pr_payload, _headers = _registered_worktree_overlay_fetch_public_rest_json(
        _registered_worktree_overlay_rest_path(pr_number),
        pr_number,
        _REGISTERED_OVERLAY_PUBLIC_REST_PR_BYTES,
    )
    if not isinstance(pr_payload, dict):
        raise RuntimeError("registered overlay REST PR response malformed")
    base = pr_payload.get("base")
    head = pr_payload.get("head")
    if not isinstance(base, dict) or not isinstance(head, dict):
        raise RuntimeError("registered overlay REST PR response missing refs")
    head_repo = head.get("repo")
    head_repo_name = _registered_worktree_overlay_rest_repository_name(head_repo)
    base_sha = base.get("sha")
    head_sha = head.get("sha")
    base_ref = base.get("ref")
    head_ref = head.get("ref")
    html_url = pr_payload.get("html_url")
    state = pr_payload.get("state")
    number = pr_payload.get("number")
    draft = pr_payload.get("draft")
    if number != pr_number:
        raise RuntimeError("registered overlay REST PR number mismatch")
    if state not in {"open", "closed"}:
        raise RuntimeError("registered overlay REST PR state malformed")
    if not isinstance(draft, bool):
        raise RuntimeError("registered overlay REST PR draft malformed")
    if not isinstance(base_ref, str) or not isinstance(head_ref, str):
        raise RuntimeError("registered overlay REST PR branch malformed")
    if not isinstance(base_sha, str) or _HEAD_SHA_RE.fullmatch(base_sha) is None:
        raise RuntimeError("registered overlay REST base SHA malformed")
    if not isinstance(head_sha, str) or _HEAD_SHA_RE.fullmatch(head_sha) is None:
        raise RuntimeError("registered overlay REST head SHA malformed")
    if head_repo_name != repository:
        raise RuntimeError("registered overlay REST head repository mismatch")
    if (
        not isinstance(html_url, str)
        or _PUBLIC_GITHUB_PR_URL_RE.fullmatch(html_url) is None
        or not _registered_worktree_overlay_rest_pr_url_allowed(html_url, pr_number)
    ):
        raise RuntimeError("registered overlay REST PR URL malformed")
    files = _registered_worktree_overlay_files_from_rest(pr_number)
    owner, name = repository.split("/", 1)
    pr_state = {
        "number": number,
        "state": state.upper(),
        "isDraft": draft,
        "baseRefName": base_ref,
        "baseRefOid": base_sha.lower(),
        "headRefName": head_ref,
        "headRefOid": head_sha.lower(),
        "headRepository": {
            "nameWithOwner": repository,
            "owner": {"login": owner},
            "name": name,
        },
        "headRepositoryOwner": {"login": owner},
        "url": html_url,
        "files": files,
    }
    if not _registered_worktree_overlay_pr_state_shape_valid(pr_state, strict_values=True):
        raise RuntimeError("registered overlay REST normalized shape invalid")
    return pr_state


def _registered_worktree_overlay_public_rest_pr_state(
    request: IssueWorktreeExistingPrPublishRequest,
    packet: RegisteredWorktreeOverlayPacket,
) -> dict[str, Any]:
    if not _registered_worktree_overlay_rest_allowed(packet):
        raise RuntimeError("registered overlay REST fallback not allowed")
    if request.repository != _REGISTERED_OVERLAY_PUBLIC_REST_REPO:
        raise RuntimeError("registered overlay REST repository mismatch")
    if request.pr_number != packet.pr_number:
        raise RuntimeError("registered overlay REST PR number mismatch")
    return _public_skeleton_rest_pr_state(
        repository=request.repository,
        pr_number=request.pr_number,
    )


def _registered_worktree_overlay_pr_state_with_fallback(
    request: IssueWorktreeExistingPrPublishRequest,
    packet: RegisteredWorktreeOverlayPacket,
    worktree_path: Path,
) -> tuple[dict[str, Any], str]:
    try:
        pr_state = _registered_worktree_overlay_pr_state(request, worktree_path)
    except (RuntimeError, json.JSONDecodeError):
        return (
            _registered_worktree_overlay_public_rest_pr_state(request, packet),
            "public_rest",
        )
    if _registered_worktree_overlay_pr_state_shape_valid(pr_state):
        return pr_state, "gh"
    return (
        _registered_worktree_overlay_public_rest_pr_state(request, packet),
        "public_rest",
    )


def _registered_worktree_overlay_base_ref_oid(pr_state: dict[str, Any]) -> str | None:
    base_ref_oid = str(pr_state.get("baseRefOid") or "").lower()
    if _HEAD_SHA_RE.fullmatch(base_ref_oid) is None:
        return None
    return base_ref_oid


def _registered_worktree_overlay_post_push_block_reason(
    request: IssueWorktreeExistingPrPublishRequest,
    before_state: dict[str, Any],
    after_state: dict[str, Any],
    pushed_head_sha: str,
) -> str | None:
    reason = _existing_pr_publish_post_push_block_reason(
        request, after_state, pushed_head_sha
    )
    if reason is not None:
        return reason
    stable_fields = ("number", "state", "isDraft", "baseRefName", "baseRefOid", "headRefName")
    for field in stable_fields:
        if after_state.get(field) != before_state.get(field):
            return f"post_push_pr_{field}_changed"
    if _head_repository_name_with_owner(after_state) != _head_repository_name_with_owner(before_state):
        return "post_push_pr_head_repository_changed"
    if _registered_worktree_overlay_base_ref_oid(after_state) is None:
        return "post_push_pr_base_ref_oid_invalid"
    return None


def _registered_worktree_overlay_safe_source_file(
    packet: RegisteredWorktreeOverlayPacket,
    source_path: Path,
    relative_path: str,
) -> bool:
    if relative_path not in packet.allowed_files:
        return False
    if not _safe_issue_publish_file_path(relative_path):
        return False
    source_root = source_path.resolve(strict=False)
    candidate = source_path / relative_path
    resolved_candidate = candidate.resolve(strict=False)
    try:
        resolved_candidate.relative_to(source_root)
    except ValueError:
        return False
    current = source_path
    for part in Path(relative_path).parts[:-1]:
        current = current / part
        try:
            if stat.S_ISLNK(current.lstat().st_mode):
                return False
        except OSError:
            return False
    try:
        file_stat = candidate.lstat()
    except OSError:
        return False
    file_mode = file_stat.st_mode
    return (
        stat.S_ISREG(file_mode)
        and not stat.S_ISLNK(file_mode)
        and file_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH) == 0
    )


def _registered_worktree_overlay_untracked_diff_check(
    source_path: Path, relative_path: str
) -> bool:
    code, output = run_command(
        [
            "git",
            "diff",
            "--check",
            "--no-index",
            "--",
            os.devnull,
            relative_path,
        ],
        cwd=source_path,
    )
    return code in {0, 1} and not output.strip()


def _registered_worktree_overlay_index_blob(
    source_path: Path, relative_path: str
) -> str | None:
    code, output = run_command(["git", "ls-files", "--stage", "--", relative_path], cwd=source_path)
    if code != 0:
        return None
    lines = _git_status_path_lines(output)
    if len(lines) != 1:
        return None
    parts = lines[0].split()
    if len(parts) < 4 or parts[0] != "100644" or parts[2] != "0":
        return None
    blob_sha = parts[1].lower()
    if _HEAD_SHA_RE.fullmatch(blob_sha) is None:
        return None
    return blob_sha


def _registered_worktree_overlay_source_specs(
    packet: RegisteredWorktreeOverlayPacket,
    source_path: Path,
    changed_tracked_files: tuple[str, ...],
    allowed_untracked_files: tuple[str, ...],
) -> tuple[tuple[RegisteredWorktreeOverlaySourceSpec, ...] | None, str | None]:
    specs: list[RegisteredWorktreeOverlaySourceSpec] = []
    for relative_path in changed_tracked_files:
        code, _output = run_command(["git", "diff", "--quiet", "--", relative_path], cwd=source_path)
        if code == 0:
            blob_sha = _registered_worktree_overlay_index_blob(source_path, relative_path)
            if blob_sha is None:
                return None, "unsafe_source_file"
            specs.append(RegisteredWorktreeOverlaySourceSpec(relative_path, blob_sha))
        elif code == 1:
            if not _registered_worktree_overlay_safe_source_file(
                packet, source_path, relative_path
            ):
                return None, "unsafe_source_file"
            specs.append(RegisteredWorktreeOverlaySourceSpec(relative_path))
        else:
            return None, "source_diff_status_failed"
    for relative_path in allowed_untracked_files:
        if not _registered_worktree_overlay_safe_source_file(
            packet, source_path, relative_path
        ):
            return None, "unsafe_source_file"
        if not _registered_worktree_overlay_untracked_diff_check(
            source_path, relative_path
        ):
            return None, "untracked_diff_check_failed"
        specs.append(RegisteredWorktreeOverlaySourceSpec(relative_path))
    return tuple(specs), None


def _registered_worktree_overlay_validate_tracked_whitespace(
    source_path: Path,
    specs: tuple[RegisteredWorktreeOverlaySourceSpec, ...],
) -> str | None:
    tracked_specs = tuple(spec for spec in specs if spec.path)
    if not tracked_specs:
        return None
    temp_index = tempfile.NamedTemporaryFile(prefix="runner-overlay-validate-index-", delete=False)
    temp_index_path = Path(temp_index.name)
    temp_index.close()
    try:
        temp_index_path.unlink(missing_ok=True)
        code, _output = _git_with_temporary_index(
            ["git", "read-tree", "HEAD"],
            source_path,
            temp_index_path,
        )
        if code != 0:
            return "temporary_index_failed"
        for spec in tracked_specs:
            if spec.blob_sha is None:
                code, _output = _git_with_temporary_index(
                    ["git", "update-index", "--add", "--", spec.path],
                    source_path,
                    temp_index_path,
                )
            else:
                code, _output = _git_with_temporary_index(
                    [
                        "git",
                        "update-index",
                        "--add",
                        "--cacheinfo",
                        "100644",
                        spec.blob_sha,
                        spec.path,
                    ],
                    source_path,
                    temp_index_path,
                )
            if code != 0:
                return "temporary_index_failed"
        code, _output = _git_with_temporary_index(
            ["git", "diff", "--check", "--cached", "HEAD", "--", *(spec.path for spec in tracked_specs)],
            source_path,
            temp_index_path,
        )
        if code != 0:
            return "diff_check_failed"
        return None
    finally:
        temp_index_path.unlink(missing_ok=True)


def _overlay_registered_worktree_commit(
    packet: RegisteredWorktreeOverlayPacket,
    source_path: Path,
    specs: tuple[RegisteredWorktreeOverlaySourceSpec, ...],
) -> tuple[str | None, str | None]:
    temp_index = tempfile.NamedTemporaryFile(prefix="runner-overlay-index-", delete=False)
    temp_index_path = Path(temp_index.name)
    temp_index.close()
    try:
        temp_index_path.unlink(missing_ok=True)
        code, _output = _git_with_temporary_index(
            ["git", "read-tree", packet.target_head_sha],
            source_path,
            temp_index_path,
        )
        if code != 0:
            return None, "temporary_index_failed"
        for spec in specs:
            if spec.blob_sha is None:
                code, output = run_command(
                    [
                        "git",
                        "hash-object",
                        "-w",
                        f"--path={spec.path}",
                        str(source_path / spec.path),
                    ],
                    cwd=source_path,
                )
                if code != 0:
                    return None, "temporary_index_failed"
                blob_lines = _git_status_path_lines(output)
                blob_sha = blob_lines[0].lower() if blob_lines else ""
                if _HEAD_SHA_RE.fullmatch(blob_sha) is None:
                    return None, "temporary_index_failed"
            else:
                blob_sha = spec.blob_sha
            code, _output = _git_with_temporary_index(
                ["git", "update-index", "--add", "--cacheinfo", "100644", blob_sha, spec.path],
                source_path,
                temp_index_path,
            )
            if code != 0:
                return None, "temporary_index_failed"
        code, output = _git_with_temporary_index(
            ["git", "write-tree"], source_path, temp_index_path
        )
        if code != 0:
            return None, "temporary_index_failed"
        tree_lines = _git_status_path_lines(output)
        tree_sha = tree_lines[0].lower() if tree_lines else ""
        if _HEAD_SHA_RE.fullmatch(tree_sha) is None:
            return None, "tree_verification_failed"
        code, output = run_command(
            [
                "git",
                "commit-tree",
                tree_sha,
                "-p",
                packet.target_head_sha,
                "-m",
                f"Overlay registered worktree packet {packet.packet_id}",
            ],
            cwd=source_path,
        )
        if code != 0:
            return None, "commit_failed"
        commit_lines = _git_status_path_lines(output)
        commit_sha = commit_lines[0].lower() if commit_lines else ""
        if _HEAD_SHA_RE.fullmatch(commit_sha) is None:
            return None, "commit_verification_failed"
        return commit_sha, None
    finally:
        temp_index_path.unlink(missing_ok=True)


def overlay_registered_worktree_to_existing_pr(body: str) -> str:
    task_id = OVERLAY_REGISTERED_WORKTREE_TO_EXISTING_PR
    request, reason = _registered_worktree_overlay_metadata(body)
    if reason is not None:
        return _maintenance_report("NEEDS_OPERATOR", task_id, [f"reason={reason}"], "not_met")
    assert request is not None
    packet = request.packet
    allowed_files = frozenset(packet.allowed_files)
    status_lines = [
        f"repository={REPO}",
        f"recovery_packet={packet.packet_id}",
        f"source_issue={packet.source_issue}",
        f"expected_source_branch={packet.source_branch}",
        f"pull_request={packet.pr_number}",
        f"expected_target_branch={packet.target_branch}",
        f"expected_target_head_sha={packet.target_head_sha}",
        f"allowed_files_count={len(packet.allowed_files)}",
    ]

    try:
        source_path = _registered_worktree_overlay_source_path(packet)
    except (KeyError, ValueError):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=issue_worktree_path_unsafe"], "not_met"
        )
    if not source_path.exists():
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=issue_worktree_missing"], "not_met"
        )
    if not (source_path / ".git").exists():
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=issue_worktree_git_missing"], "not_met"
        )

    existing_request = IssueWorktreeExistingPrPublishRequest(
        repository=REPO,
        source_issue=packet.source_issue,
        expected_source_branch=packet.source_branch,
        pr_number=packet.pr_number,
        expected_pr_head_sha=packet.target_head_sha,
        expected_pr_head_branch=packet.target_branch,
        allowed_files=allowed_files,
    )
    try:
        pr_state, pr_metadata_source = _registered_worktree_overlay_pr_state_with_fallback(
            existing_request, packet, source_path
        )
    except (RuntimeError, json.JSONDecodeError):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_pr_metadata status=failed"], "not_met"
        )
    pr_reason = _existing_pr_publish_block_reason(existing_request, pr_state)
    pre_push_pr_files = _existing_pr_publish_file_paths(pr_state)
    if pr_reason is not None:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, f"reason={pr_reason}"], "not_met")
    base_ref_oid = _registered_worktree_overlay_base_ref_oid(pr_state)
    if base_ref_oid is None:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=base_ref_oid_invalid"], "not_met")
    pr_url = _existing_pr_publish_pr_url(pr_state)
    assert pr_url is not None
    status_lines.extend(
        (
            "step=read_pr_metadata status=done",
            f"pr_metadata_source={pr_metadata_source}",
            f"pre_push_pr_file_count={len(pre_push_pr_files)}",
            f"base_ref_oid={base_ref_oid}",
            f"pr_url={pr_url}",
        )
    )

    code, output = run_command(["git", "branch", "--show-current"], cwd=source_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_current_branch status=failed"], "not_met"
        )
    current_branch_lines = _git_status_path_lines(output)
    current_branch = current_branch_lines[0] if current_branch_lines else ""
    status_lines.append(f"current_branch={current_branch}")
    if current_branch != packet.source_branch:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=source_branch_mismatch"], "not_met")

    code, output = run_command(["git", "remote", "get-url", "origin"], cwd=source_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_origin_remote status=failed"], "not_met"
        )
    if not _remote_url_matches_project_repo(output, REPO):
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=origin_remote_mismatch"], "not_met")

    code, output = run_command(["git", "diff", "--name-only", "HEAD", "--"], cwd=source_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_changed_tracked_files status=failed"], "not_met"
        )
    changed_tracked_files = _git_status_path_lines(output)
    if not all(_safe_issue_publish_file_path(path) for path in changed_tracked_files):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=changed_tracked_file_path_unsafe"], "not_met"
        )
    code, output = run_command(["git", "ls-files", "--others", "--exclude-standard"], cwd=source_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_untracked_files status=failed"], "not_met"
        )
    untracked_files = _git_status_path_lines(output)
    if not all(_safe_issue_publish_file_path(path) or _is_ignored_issue_publish_untracked_path(path) for path in untracked_files):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=untracked_file_path_unsafe"], "not_met"
        )
    unexpected_untracked_files = [
        path for path in untracked_files if not _is_ignored_issue_publish_untracked_path(path) and path not in allowed_files
    ]
    allowed_untracked_files = [
        path for path in untracked_files if not _is_ignored_issue_publish_untracked_path(path) and path in allowed_files
    ]
    if unexpected_untracked_files:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=unexpected_untracked_files"], "not_met")
    validated_files = tuple(dict.fromkeys([*changed_tracked_files, *allowed_untracked_files]))
    if not set(validated_files) <= allowed_files:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=changed_files_outside_allowlist"], "not_met")
    if not validated_files:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=no_publishable_changes"], "not_met")
    status_lines.extend(
        (
            f"changed_tracked_files_count={len(changed_tracked_files)}",
            f"allowed_untracked_files_count={len(allowed_untracked_files)}",
            f"validated_publish_files_count={len(validated_files)}",
        )
    )

    specs, source_file_reason = _registered_worktree_overlay_source_specs(
        packet,
        source_path,
        tuple(changed_tracked_files),
        tuple(allowed_untracked_files),
    )
    if source_file_reason is not None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"reason={source_file_reason}"],
            "not_met",
        )
    assert specs is not None
    whitespace_reason = _registered_worktree_overlay_validate_tracked_whitespace(
        source_path, specs
    )
    if whitespace_reason is not None:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, f"reason={whitespace_reason}"], "not_met"
        )

    code, _output = run_command(["git", "cat-file", "-e", f"{base_ref_oid}^{{commit}}"], cwd=source_path)
    if code != 0:
        code, _output = run_command(
            ["git", "fetch", "origin", "main:refs/remotes/origin/main"],
            cwd=source_path,
        )
        if code != 0:
            return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=base_object_unavailable"], "not_met")
        code, output = run_command(["git", "rev-parse", "refs/remotes/origin/main"], cwd=source_path)
        fetched_lines = _git_status_path_lines(output) if code == 0 else []
        fetched_sha = fetched_lines[0].lower() if fetched_lines else ""
        if fetched_sha != base_ref_oid:
            return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=fetched_base_sha_mismatch"], "not_met")

    code, _output = run_command(["git", "cat-file", "-e", f"{packet.target_head_sha}^{{commit}}"], cwd=source_path)
    if code != 0:
        code, _output = run_command(
            ["git", "fetch", "origin", f"{packet.target_branch}:refs/remotes/origin/{packet.target_branch}"],
            cwd=source_path,
        )
        if code != 0:
            return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=target_object_unavailable"], "not_met")
        code, output = run_command(["git", "rev-parse", f"refs/remotes/origin/{packet.target_branch}"], cwd=source_path)
        fetched_lines = _git_status_path_lines(output) if code == 0 else []
        fetched_sha = fetched_lines[0].lower() if fetched_lines else ""
        if fetched_sha != packet.target_head_sha:
            return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=fetched_target_sha_mismatch"], "not_met")

    new_commit_sha, commit_reason = _overlay_registered_worktree_commit(packet, source_path, specs)
    if commit_reason is not None:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, f"reason={commit_reason}"], "not_met")
    assert new_commit_sha is not None
    status_lines.append(f"constructed_head_sha={new_commit_sha}")

    code, output = run_command(["git", "rev-parse", f"{new_commit_sha}^"], cwd=source_path)
    parent_lines = _git_status_path_lines(output) if code == 0 else []
    parent_sha = parent_lines[0].lower() if parent_lines else ""
    if parent_sha != packet.target_head_sha:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=commit_parent_verification_failed"], "not_met")
    code, diff_files = _git_changed_files_between(packet.target_head_sha, new_commit_sha, source_path)
    if code != 0:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=commit_diff_verification_failed"], "not_met")
    if not diff_files <= allowed_files:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=commit_diff_outside_allowlist"], "not_met")
    code, pr_diff_files = _git_changed_files_between(base_ref_oid, new_commit_sha, source_path)
    if code != 0:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=pr_diff_verification_failed"], "not_met")
    if not pre_push_pr_files <= pr_diff_files:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=pre_existing_pr_files_missing"], "not_met")

    code, _output = run_command(
        [
            "git",
            "push",
            "origin",
            f"--force-with-lease={packet.target_branch}:{packet.target_head_sha}",
            f"{new_commit_sha}:refs/heads/{packet.target_branch}",
        ],
        cwd=source_path,
    )
    if code != 0:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=push_failed"], "not_met")

    try:
        post_push_pr_state, post_push_pr_metadata_source = (
            _registered_worktree_overlay_pr_state_with_fallback(
                existing_request, packet, source_path
            )
        )
    except (RuntimeError, json.JSONDecodeError):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=post_push_read_pr_metadata status=failed"], "not_met"
        )
    post_reason = _registered_worktree_overlay_post_push_block_reason(existing_request, pr_state, post_push_pr_state, new_commit_sha)
    if post_reason is not None:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, f"reason={post_reason}"], "not_met")
    post_push_pr_files = _existing_pr_publish_file_paths(post_push_pr_state)
    if not pre_push_pr_files <= post_push_pr_files:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=pre_existing_pr_files_missing"], "not_met")
    newly_introduced_files = post_push_pr_files - pre_push_pr_files
    if not newly_introduced_files <= allowed_files:
        return _maintenance_report("BLOCKED", task_id, [*status_lines, "reason=new_pr_files_outside_allowlist"], "not_met")
    status_lines.extend(
        (
            "step=push_expected_pr_branch status=done",
            "step=post_push_read_pr_metadata status=done",
            f"post_push_pr_metadata_source={post_push_pr_metadata_source}",
            f"pushed_head_sha={new_commit_sha}",
            f"post_push_pr_changed_files_count={len(post_push_pr_files)}",
            f"new_pr_changed_files_count={len(newly_introduced_files)}",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def publish_issue_worktree_to_existing_pr(body: str) -> str:
    task_id = PUBLISH_ISSUE_WORKTREE_TO_EXISTING_PR
    request, reason = _existing_pr_publish_metadata(body)
    if reason is not None:
        return _maintenance_report("NEEDS_OPERATOR", task_id, [f"reason={reason}"], "not_met")
    assert request is not None

    status_lines = [
        f"repository={request.repository}",
        f"source_issue={request.source_issue}",
        f"expected_source_branch={request.expected_source_branch}",
        f"pull_request={request.pr_number}",
        f"expected_pr_head_branch={request.expected_pr_head_branch}",
        f"expected_pr_head_sha={request.expected_pr_head_sha}",
        f"allowed_files_count={len(request.allowed_files)}",
    ]
    try:
        worktree_path = _ensure_safe_issue_publish_worktree_path(
            _issue_publish_worktree_path(request.source_issue)
        )
    except ValueError:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=issue_worktree_path_unsafe"],
            "not_met",
        )

    if worktree_path.name != f"issue-{request.source_issue}":
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=issue_worktree_path_mismatch"],
            "not_met",
        )
    status_lines.append(f"issue_worktree_id=issue-{request.source_issue}")
    if not worktree_path.exists():
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=issue_worktree_missing"], "not_met"
        )
    if not (worktree_path / ".git").exists():
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=issue_worktree_git_missing"], "not_met"
        )

    try:
        pr_state = _existing_pr_publish_pr_state(request, worktree_path)
    except (RuntimeError, json.JSONDecodeError):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_pr_metadata status=failed"],
            "not_met",
        )
    pr_reason = _existing_pr_publish_block_reason(request, pr_state)
    pre_push_pr_files = _existing_pr_publish_file_paths(pr_state)
    if pr_reason is not None:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, f"reason={pr_reason}"], "not_met"
        )
    pr_url = _existing_pr_publish_pr_url(pr_state)
    assert pr_url is not None
    status_lines.extend(
        (
            "step=read_pr_metadata status=done",
            f"pre_push_pr_changed_files_count={len(pre_push_pr_files)}",
            f"pr_url={pr_url}",
        )
    )

    code, output = run_command(["git", "branch", "--show-current"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_current_branch status=failed"],
            "not_met",
        )
    current_branch_lines = _git_status_path_lines(output)
    current_branch = current_branch_lines[0] if current_branch_lines else ""
    status_lines.append(f"current_branch={current_branch}")
    if current_branch != request.expected_source_branch:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=source_branch_mismatch"], "not_met"
        )

    code, output = run_command(["git", "remote", "get-url", "origin"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_origin_remote status=failed"],
            "not_met",
        )
    if not _remote_url_matches_project_repo(output, request.repository):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=origin_remote_mismatch"], "not_met"
        )

    code, _output = run_command(
        ["git", "merge-base", "--is-ancestor", request.expected_pr_head_sha, "HEAD"],
        cwd=worktree_path,
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=source_not_derived_from_expected_pr_head"],
            "not_met",
        )
    status_lines.append("step=verify_source_ancestor status=done")

    code, output = run_command(["git", "diff", "--name-only", "HEAD", "--"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_changed_tracked_files status=failed"],
            "not_met",
        )
    changed_tracked_files = _git_status_path_lines(output)
    if not all(_safe_issue_publish_file_path(path) for path in changed_tracked_files):
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=changed_tracked_file_path_unsafe"], "not_met"
        )

    code, output = run_command(
        ["git", "ls-files", "--others", "--exclude-standard"], cwd=worktree_path
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_untracked_files status=failed"],
            "not_met",
        )
    untracked_files = _git_status_path_lines(output)
    unexpected_untracked_files = [
        path
        for path in untracked_files
        if not _is_ignored_issue_publish_untracked_path(path)
        and path not in request.allowed_files
    ]
    allowed_untracked_files = [
        path
        for path in untracked_files
        if not _is_ignored_issue_publish_untracked_path(path)
        and path in request.allowed_files
    ]
    if unexpected_untracked_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=unexpected_untracked_files"], "not_met"
        )
    validated_publish_files = [*changed_tracked_files, *allowed_untracked_files]
    if not set(validated_publish_files) <= set(request.allowed_files):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=changed_files_outside_allowlist"],
            "not_met",
        )
    if not validated_publish_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=no_publishable_changes"], "not_met"
        )
    status_lines.extend(
        (
            f"changed_tracked_files_count={len(changed_tracked_files)}",
            f"allowed_untracked_files_count={len(allowed_untracked_files)}",
            f"validated_publish_files_count={len(validated_publish_files)}",
        )
    )

    code, _output = run_command(
        ["git", "diff", "--check", "--", *validated_publish_files],
        cwd=worktree_path,
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=diff_check_failed"], "not_met"
        )
    code, _output = run_command(
        ["git", "add", "--", *validated_publish_files], cwd=worktree_path
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=staging_failed"], "not_met"
        )
    code, _output = run_command(
        ["git", "commit", "-m", f"Publish issue #{request.source_issue} worktree to existing PR"],
        cwd=worktree_path,
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=commit_failed"], "not_met"
        )
    code, output = run_command(["git", "rev-parse", "HEAD"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "step=read_post_commit_head status=failed"], "not_met"
        )
    pushed_head_lines = _git_status_path_lines(output)
    pushed_head_sha = pushed_head_lines[0].lower() if pushed_head_lines else ""
    if _HEAD_SHA_RE.fullmatch(pushed_head_sha) is None or pushed_head_sha == request.expected_pr_head_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=post_commit_head_invalid_or_unchanged"],
            "not_met",
        )
    status_lines.append(f"pushed_head_sha={pushed_head_sha}")

    code, _output = run_command(
        [
            "git",
            "push",
            "origin",
            f"--force-with-lease={request.expected_pr_head_branch}:{request.expected_pr_head_sha}",
            f"HEAD:refs/heads/{request.expected_pr_head_branch}",
        ],
        cwd=worktree_path,
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=push_failed"], "not_met"
        )

    post_push_pr_state, post_reason, post_push_attempts = (
        _existing_pr_publish_post_push_state_with_exact_head(
            request, worktree_path, pushed_head_sha
        )
    )
    if post_reason == "post_push_read_pr_metadata_failed":
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=post_push_read_pr_metadata status=failed"],
            "not_met",
        )
    if post_reason is not None:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, f"reason={post_reason}"], "not_met"
        )
    assert post_push_pr_state is not None
    post_push_pr_files = _existing_pr_publish_file_paths(post_push_pr_state)
    if not pre_push_pr_files <= post_push_pr_files:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=pre_existing_pr_files_missing"],
            "not_met",
        )
    newly_introduced_files = post_push_pr_files - pre_push_pr_files
    if not newly_introduced_files <= set(request.allowed_files):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=new_pr_files_outside_allowlist"],
            "not_met",
        )
    status_lines.extend(
        (
            "step=push_expected_pr_branch status=done",
            "step=post_push_read_pr_metadata status=done",
            f"post_push_pr_metadata_attempts={post_push_attempts}",
            f"post_push_pr_changed_files_count={len(post_push_pr_files)}",
            f"new_pr_changed_files_count={len(newly_introduced_files)}",
        )
    )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def _issue_worktree_publish_validated_report(
    body: str,
    task_id: str,
    *,
    publish: bool,
    explicit_recovery_route: bool = False,
    target_project_route: bool = False,
) -> str:
    metadata = (body or "").split("```task", 1)[0]
    failure_status = (
        "NEEDS_OPERATOR"
        if explicit_recovery_route or target_project_route
        else "BLOCKED"
    )
    request, reason = _issue_worktree_publish_inspection_metadata(
        body,
        require_repository=publish,
        explicit_recovery_route=explicit_recovery_route,
        target_project_route=target_project_route,
    )
    if reason is not None:
        return _maintenance_report(
            failure_status, task_id, [f"reason={reason}"], "not_met"
        )
    assert request is not None

    status_lines = [
        f"target_project={request.target_project}",
        f"repository={request.repository}",
        f"source_issue={request.source_issue}",
        f"base_branch={request.base_branch}",
        f"expected_branch={request.expected_branch}",
        f"draft_pr={str(request.draft_pr).lower()}",
        f"allowed_files_count={len(request.allowed_files)}",
    ]
    if target_project_route:
        status_lines.append(
            f"target_project_route={request.target_project}:{request.repository}"
        )
    try:
        if target_project_route:
            worktree_path = _ensure_safe_target_project_issue_publish_worktree_path(
                request
            )
        else:
            worktree_path = _ensure_safe_issue_publish_worktree_path(
                _issue_publish_worktree_path(request.source_issue)
            )
    except ValueError:
        return _maintenance_report(
            failure_status,
            task_id,
            [*status_lines, "reason=issue_worktree_path_unsafe"],
            "not_met",
        )

    status_lines.append(f"issue_worktree_id=issue-{request.source_issue}")
    if not worktree_path.exists():
        return _maintenance_report(
            failure_status,
            task_id,
            [*status_lines, "reason=issue_worktree_missing"],
            "not_met",
        )
    if not (worktree_path / ".git").exists():
        return _maintenance_report(
            failure_status,
            task_id,
            [*status_lines, "reason=issue_worktree_git_missing"],
            "not_met",
        )

    if explicit_recovery_route and not target_project_route:
        cross_branch_request, cross_branch_reason = (
            _issue_worktree_publish_cross_branch_request(body, metadata, request)
        )
        if cross_branch_reason is not None:
            return _maintenance_report(
                failure_status,
                task_id,
                [
                    *status_lines,
                    f"step=publish_override status=failed reason={cross_branch_reason}",
                ],
                "not_met",
            )
        if cross_branch_request is not None:
            status_lines.extend(
                (
                    f"source_worktree_branch={cross_branch_request.source_worktree_branch}",
                    f"expected_source_branch={cross_branch_request.source_worktree_branch}",
                    f"output_branch={cross_branch_request.output_branch}",
                    "step=publish_override status=done reason=publish_override_valid",
                    f"publish_override_hash={cross_branch_request.override_hash}",
                )
            )
            return _issue_worktree_publish_cross_branch_existing_pr(
                task_id, cross_branch_request, worktree_path, status_lines
            )

    code, output = run_command(["git", "branch", "--show-current"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_current_branch status=failed"],
            "not_met",
        )
    current_branch_lines = _git_status_path_lines(output)
    current_branch = current_branch_lines[0] if current_branch_lines else ""
    status_lines.extend(
        ("step=read_current_branch status=done", f"current_branch={current_branch}")
    )
    if current_branch != request.expected_branch:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=branch_mismatch"],
            "not_met",
        )

    code, output = run_command(["git", "remote", "get-url", "origin"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_origin_remote status=failed"],
            "not_met",
        )
    if not _remote_url_matches_project_repo(output, request.repository):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=verify_origin_remote status=failed"],
            "not_met",
        )
    status_lines.extend(
        ("step=read_origin_remote status=done", "step=verify_origin_remote status=done")
    )

    verified_base_sha: str | None = None
    exact_base_changed_files: list[str] = []
    if target_project_route:
        verified_base_sha, base_reason = _issue_worktree_publish_fetch_and_verify_base(
            request, worktree_path
        )
        if base_reason is not None or verified_base_sha is None:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, f"reason={base_reason or 'fetch_base_failed'}"],
                "not_met",
            )
        status_lines.extend(
            (
                "step=fetch_verified_base status=done",
                f"verified_base_branch={request.base_branch}",
                f"verified_base_sha={verified_base_sha}",
            )
        )
        code, _output = run_command(
            ["git", "merge-base", "--is-ancestor", verified_base_sha, "HEAD"],
            cwd=worktree_path,
        )
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "reason=source_not_derived_from_exact_base"],
                "not_met",
            )
        status_lines.append("step=verify_source_ancestor status=done")
        code, output = run_command(
            ["git", "diff", "--name-only", f"{verified_base_sha}...HEAD", "--"],
            cwd=worktree_path,
        )
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "step=read_exact_base_diff status=failed"],
                "not_met",
            )
        exact_base_changed_files = _git_status_path_lines(output)
        if not all(_safe_issue_publish_file_path(path) for path in exact_base_changed_files):
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "reason=exact_base_changed_file_path_unsafe"],
                "not_met",
            )
        if not set(exact_base_changed_files) <= set(request.allowed_files):
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "reason=exact_base_changed_files_outside_allowlist"],
                "not_met",
            )
        status_lines.extend(
            (
                "step=read_exact_base_diff status=done",
                f"exact_base_changed_files_count={len(exact_base_changed_files)}",
            )
        )

    code, output = run_command(["git", "diff", "--name-only", "HEAD", "--"], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_changed_tracked_files status=failed"],
            "not_met",
        )
    changed_tracked_files = _git_status_path_lines(output)
    if not all(_safe_issue_publish_file_path(path) for path in changed_tracked_files):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                "step=read_changed_tracked_files status=done",
                "reason=changed_tracked_file_path_unsafe",
            ],
            "not_met",
        )
    status_lines.extend(
        (
            "step=read_changed_tracked_files status=done",
            f"changed_tracked_files_count={len(changed_tracked_files)}",
            f"changed_tracked_files={','.join(changed_tracked_files) if changed_tracked_files else '(none)'}",
        )
    )

    code, output = run_command(
        ["git", "ls-files", "--others", "--exclude-standard"], cwd=worktree_path
    )
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=read_untracked_files status=failed"],
            "not_met",
        )
    untracked_files = _git_status_path_lines(output)
    unexpected_untracked_files = [
        path
        for path in untracked_files
        if not _is_ignored_issue_publish_untracked_path(path)
        and path not in request.allowed_files
    ]
    allowed_untracked_files = [
        path
        for path in untracked_files
        if not _is_ignored_issue_publish_untracked_path(path)
        and path in request.allowed_files
    ]
    status_lines.extend(
        (
            "step=read_untracked_files status=done",
            f"unexpected_untracked_files_count={len(unexpected_untracked_files)}",
            "unexpected_untracked_files="
            f"{json.dumps(unexpected_untracked_files, sort_keys=True)}",
            f"allowed_untracked_files_count={len(allowed_untracked_files)}",
            "allowed_untracked_files="
            f"{json.dumps(allowed_untracked_files, sort_keys=True)}",
        )
    )
    if unexpected_untracked_files:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=unexpected_untracked_files"],
            "not_met",
        )

    validated_publish_files = [*changed_tracked_files, *allowed_untracked_files]
    changed_files_allowed = set(validated_publish_files) <= set(request.allowed_files)
    status_lines.append(
        f"tracked_files_match_allowlist={str(changed_files_allowed).lower()}"
    )
    if not changed_files_allowed:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=changed_tracked_files_outside_allowlist"],
            "not_met",
        )
    status_lines.extend(
        (
            f"validated_publish_files_count={len(validated_publish_files)}",
            "validated_publish_files="
            f"{','.join(validated_publish_files) if validated_publish_files else '(none)'}",
        )
    )
    if target_project_route and not validated_publish_files and not exact_base_changed_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=no_publishable_changes"], "not_met"
        )

    if not publish:
        return _maintenance_report("DONE", task_id, status_lines, "met")

    target_existing_pr_number: int | None = None
    target_existing_pr_head_sha: str | None = None
    target_existing_pr_head_branch: str | None = None
    target_existing_pr_url: str | None = None
    target_existing_pr_pre_files: frozenset[str] = frozenset()

    existing_pr_lookup = _issue_worktree_publish_existing_pr_url(
        request,
        worktree_path,
        verified_base_sha=verified_base_sha if target_project_route else None,
    )
    status_lines.append(f"existing_pr_lookup={existing_pr_lookup.reason}")
    if existing_pr_lookup.reason == "existing_pr_lookup_unavailable":
        if not explicit_recovery_route:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [
                    *status_lines,
                    "step=read_existing_pr status=failed "
                    "reason=existing_pr_lookup_unavailable",
                ],
                "not_met",
            )
        override_reason, override_hash = _issue_worktree_publish_override_result(
            metadata, request
        )
        if override_reason != "publish_override_valid":
            return _maintenance_report(
                failure_status,
                task_id,
                [
                    *status_lines,
                    f"step=publish_override status=failed reason={override_reason}",
                    "reason=existing_pr_lookup_unavailable",
                ],
                "not_met",
            )
        status_lines.append(
            "step=publish_override status=done reason=publish_override_valid"
        )
        assert override_hash is not None
        status_lines.append(f"publish_override_hash={override_hash}")
        if not _issue_worktree_publish_remote_branch_absent(request, worktree_path):
            return _maintenance_report(
                failure_status,
                task_id,
                [
                    *status_lines,
                    "step=verify_remote_branch_absent status=failed "
                    "reason=remote_branch_conflict",
                    f"approved_override_hash={override_hash}",
                ],
                "not_met",
            )
        status_lines.append("step=verify_remote_branch_absent status=done")
    elif existing_pr_lookup.reason == "existing_pr_found":
        assert existing_pr_lookup.pr_url is not None
        if target_project_route:
            assert verified_base_sha is not None
            pr_state = existing_pr_lookup.pr_state or {}
            (
                binding_reason,
                target_existing_pr_number,
                target_existing_pr_head_sha,
                target_existing_pr_head_branch,
            ) = _issue_worktree_publish_target_existing_pr_binding_reason(
                body, request, pr_state, verified_base_sha=verified_base_sha
            )
            if binding_reason is not None:
                return _maintenance_report(
                    "BLOCKED",
                    task_id,
                    [*status_lines, f"reason={binding_reason}"],
                    "not_met",
                )
            target_existing_pr_url = existing_pr_lookup.pr_url
            target_existing_pr_pre_files = _existing_pr_publish_file_paths(pr_state)
            status_lines.extend(
                (
                    "step=read_existing_pr status=done",
                    f"pull_request={target_existing_pr_number}",
                    f"existing_pr_url={target_existing_pr_url}",
                    f"existing_pr_head_branch={target_existing_pr_head_branch}",
                    f"existing_pr_head_sha={target_existing_pr_head_sha}",
                    f"pre_push_pr_changed_files_count={len(target_existing_pr_pre_files)}",
                )
            )
        else:
            return _maintenance_report(
                "DONE",
                task_id,
                [
                    *status_lines,
                    "step=read_existing_pr status=done",
                    f"existing_pr_url={existing_pr_lookup.pr_url}",
                ],
                "met",
            )
    else:
        status_lines.append("step=read_existing_pr status=done")
        if (
            explicit_recovery_route
            and _body_field(metadata, "Publish Override") is not None
        ):
            status_lines.append(
                "step=publish_override status=skipped reason=existing_pr_not_found"
            )
        if existing_pr_lookup.reason != "existing_pr_not_found":
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [
                    *status_lines,
                    "step=read_existing_pr status=failed "
                    "reason=existing_pr_lookup_unavailable",
                ],
                "not_met",
            )

    if target_project_route and target_existing_pr_number is not None and not validated_publish_files:
        return _maintenance_report(
            "BLOCKED", task_id, [*status_lines, "reason=no_publishable_recovery_changes"], "not_met"
        )

    if validated_publish_files:
        if target_project_route:
            assert verified_base_sha is not None
            code, _output = run_command(
                ["git", "diff", "--check", f"{verified_base_sha}...HEAD", "--"],
                cwd=worktree_path,
            )
            if code != 0:
                return _maintenance_report(
                    "BLOCKED",
                    task_id,
                    [
                        *status_lines,
                        "step=exact_base_diff_check status=failed "
                        "reason=diff_check_failed",
                    ],
                    "not_met",
                )
            status_lines.append("step=exact_base_diff_check status=done")
        code, _output = run_command(
            ["git", "diff", "--check", "--", *validated_publish_files],
            cwd=worktree_path,
        )
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [
                    *status_lines,
                    "step=diff_check status=failed reason=diff_check_failed",
                ],
                "not_met",
            )
        status_lines.append("step=diff_check status=done")

        code, output = run_command(["git", "rev-parse", "HEAD"], cwd=worktree_path)
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "step=read_pre_commit_head status=failed"],
                "not_met",
            )
        pre_commit_head_lines = _git_status_path_lines(output)
        pre_commit_head = pre_commit_head_lines[0] if pre_commit_head_lines else ""

        code, _output = run_command(
            ["git", "add", "--", *validated_publish_files], cwd=worktree_path
        )
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [
                    *status_lines,
                    "step=stage_validated_files status=failed reason=staging_failed",
                ],
                "not_met",
            )
        status_lines.append("step=stage_validated_files status=done")

        code, _output = run_command(
            [
                "git",
                "commit",
                "-m",
                (
                    f"Publish target project issue #{request.source_issue} worktree"
                    if request.target_project_route
                    else f"Publish issue #{request.source_issue} worktree"
                ),
            ],
            cwd=worktree_path,
        )
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [
                    *status_lines,
                    "step=commit_validated_files status=failed reason=commit_failed",
                ],
                "not_met",
            )
        status_lines.append("step=commit_validated_files status=done")

        code, output = run_command(["git", "rev-parse", "HEAD"], cwd=worktree_path)
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "step=read_post_commit_head status=failed"],
                "not_met",
            )
        post_commit_head_lines = _git_status_path_lines(output)
        post_commit_head = post_commit_head_lines[0] if post_commit_head_lines else ""
        if (
            not pre_commit_head
            or not post_commit_head
            or post_commit_head == pre_commit_head
        ):
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [
                    *status_lines,
                    "step=verify_commit_head_moved status=failed "
                    "reason=branch_head_did_not_move",
                ],
                "not_met",
            )
        status_lines.append("step=verify_commit_head_moved status=done")
        pushed_head_sha = post_commit_head.lower()
    else:
        branch_diff_base = verified_base_sha if target_project_route else request.base_branch
        assert branch_diff_base is not None
        if target_project_route:
            code, _output = run_command(
                ["git", "diff", "--check", f"{branch_diff_base}...HEAD", "--"],
                cwd=worktree_path,
            )
            if code != 0:
                return _maintenance_report(
                    "BLOCKED",
                    task_id,
                    [
                        *status_lines,
                        "step=exact_base_diff_check status=failed "
                        "reason=diff_check_failed",
                    ],
                    "not_met",
                )
            status_lines.append("step=exact_base_diff_check status=done")
        code, _output = run_command(
            ["git", "diff", "--quiet", f"{branch_diff_base}...HEAD", "--"],
            cwd=worktree_path,
        )
        if code == 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "reason=no_publishable_changes"],
                "not_met",
            )
        if code != 1:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "step=read_branch_diff status=failed"],
                "not_met",
            )
        status_lines.append("step=read_branch_diff status=done")
        code, output = run_command(["git", "rev-parse", "HEAD"], cwd=worktree_path)
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "step=read_publish_head status=failed"],
                "not_met",
            )
        pushed_head_lines = _git_status_path_lines(output)
        pushed_head_sha = pushed_head_lines[0].lower() if pushed_head_lines else ""
    if _HEAD_SHA_RE.fullmatch(pushed_head_sha) is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=publish_head_invalid"],
            "not_met",
        )

    if target_existing_pr_number is not None:
        assert target_existing_pr_head_sha is not None
        assert target_existing_pr_head_branch is not None
        assert target_existing_pr_url is not None
        code, _output = run_command(
            [
                "git",
                "push",
                "origin",
                f"--force-with-lease={target_existing_pr_head_branch}:{target_existing_pr_head_sha}",
                f"HEAD:refs/heads/{target_existing_pr_head_branch}",
            ],
            cwd=worktree_path,
        )
        if code != 0:
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "step=push_existing_pr_branch status=failed reason=push_failed"],
                "not_met",
            )
        status_lines.append("step=push_existing_pr_branch status=done")

        assert verified_base_sha is not None
        try:
            (
                post_push_pr_state,
                post_push_pr_metadata_source,
            ) = _issue_worktree_publish_post_create_pr_state(
                request, worktree_path, target_existing_pr_url
            )
        except (RuntimeError, json.JSONDecodeError):
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "step=post_push_read_pr_metadata status=failed"],
                "not_met",
            )
        if post_push_pr_state.get("number") != target_existing_pr_number:
            return _maintenance_report(
                "BLOCKED", task_id, [*status_lines, "reason=post_push_pr_number_mismatch"], "not_met"
            )
        post_reason = _issue_worktree_publish_pr_block_reason(
            request,
            post_push_pr_state,
            verified_base_sha=verified_base_sha,
            expected_head_sha=pushed_head_sha,
            post_push=True,
        )
        if post_reason is not None:
            return _maintenance_report(
                "BLOCKED", task_id, [*status_lines, f"reason={post_reason}"], "not_met"
            )
        post_push_pr_files = _existing_pr_publish_file_paths(post_push_pr_state)
        if not post_push_pr_files:
            return _maintenance_report(
                "BLOCKED", task_id, [*status_lines, "reason=post_push_pr_files_missing"], "not_met"
            )
        if not set(validated_publish_files) <= post_push_pr_files:
            return _maintenance_report(
                "BLOCKED", task_id, [*status_lines, "reason=validated_publish_files_missing"], "not_met"
            )
        if not post_push_pr_files <= set(request.allowed_files):
            return _maintenance_report(
                "BLOCKED", task_id, [*status_lines, "reason=post_push_pr_files_outside_allowlist"], "not_met"
            )
        status_lines.extend(
            (
                "step=post_push_read_pr_metadata status=done",
                f"post_push_pr_metadata_source={post_push_pr_metadata_source}",
                f"draft_pr_url={target_existing_pr_url}",
                f"pushed_head_sha={pushed_head_sha}",
                f"post_push_pr_changed_files_count={len(post_push_pr_files)}",
                f"new_pr_changed_files_count={len(post_push_pr_files - target_existing_pr_pre_files)}",
            )
        )
        return _maintenance_report("DONE", task_id, status_lines, "met")

    push_ref = f"refs/heads/{request.expected_branch}:refs/heads/{request.expected_branch}"
    code, _output = run_command(["git", "push", "origin", push_ref], cwd=worktree_path)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "step=push_expected_branch status=failed"],
            "not_met",
        )
    status_lines.append("step=push_expected_branch status=done")

    pr_url, pr_reason = _issue_worktree_publish_pr_url(request, worktree_path)
    if pr_reason is not None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"step=create_draft_pr status=failed reason={pr_reason}"],
            "not_met",
        )
    assert pr_url is not None
    status_lines.extend(
        (
            "step=create_draft_pr status=done",
            f"draft_pr_url={pr_url}",
            f"pushed_head_sha={pushed_head_sha}",
        )
    )
    if target_project_route:
        assert verified_base_sha is not None
        try:
            (
                post_push_pr_state,
                post_push_pr_metadata_source,
            ) = _issue_worktree_publish_post_create_pr_state(
                request, worktree_path, pr_url
            )
        except (RuntimeError, json.JSONDecodeError):
            return _maintenance_report(
                "BLOCKED",
                task_id,
                [*status_lines, "step=post_push_read_pr_metadata status=failed"],
                "not_met",
            )
        post_reason = _issue_worktree_publish_pr_block_reason(
            request,
            post_push_pr_state,
            verified_base_sha=verified_base_sha,
            expected_head_sha=pushed_head_sha,
            post_push=True,
        )
        if post_reason is not None:
            return _maintenance_report(
                "BLOCKED", task_id, [*status_lines, f"reason={post_reason}"], "not_met"
            )
        if post_push_pr_metadata_source != "gh":
            post_push_pr_files = _existing_pr_publish_file_paths(post_push_pr_state)
            if not post_push_pr_files:
                return _maintenance_report(
                    "BLOCKED",
                    task_id,
                    [*status_lines, "reason=post_push_pr_files_missing"],
                    "not_met",
                )
            if not set(validated_publish_files) <= post_push_pr_files:
                return _maintenance_report(
                    "BLOCKED",
                    task_id,
                    [*status_lines, "reason=validated_publish_files_missing"],
                    "not_met",
                )
            if not post_push_pr_files <= set(request.allowed_files):
                return _maintenance_report(
                    "BLOCKED",
                    task_id,
                    [*status_lines, "reason=post_push_pr_files_outside_allowlist"],
                    "not_met",
                )
            status_lines.extend(
                (
                    f"post_push_pr_metadata_source={post_push_pr_metadata_source}",
                    f"post_push_pr_changed_files_count={len(post_push_pr_files)}",
                )
            )
        status_lines.append("step=post_push_read_pr_metadata status=done")
    return _maintenance_report("DONE", task_id, status_lines, "met")


def inspect_issue_worktree_for_publish(body: str) -> str:
    return _issue_worktree_publish_validated_report(
        body, INSPECT_ISSUE_WORKTREE_FOR_PUBLISH, publish=False
    )


def publish_issue_worktree_pr(body: str) -> str:
    return _issue_worktree_publish_validated_report(
        body, PUBLISH_ISSUE_WORKTREE_PR, publish=True
    )


def publish_existing_issue_worktree(body: str) -> str:
    return _issue_worktree_publish_validated_report(
        body,
        PUBLISH_EXISTING_ISSUE_WORKTREE,
        publish=True,
        explicit_recovery_route=True,
    )



def publish_registered_target_fast_forward(body: str) -> str:
    """Source-only recovery route; never stage or move either retained worktree."""
    task_id = PUBLISH_REGISTERED_TARGET_FAST_FORWARD
    lines: list[str] = []
    push_completed = False

    def blocked(reason: str) -> str:
        return _maintenance_report("BLOCKED", task_id, [*lines, f"push_completed={str(push_completed).lower()}", f"reason={reason}"], "not_met")

    request, reason = _issue_worktree_publish_inspection_metadata(body, target_project_route=True)
    if reason or request is None:
        return blocked(reason or "metadata_missing")
    metadata = _metadata_before_task(body)
    if (_body_field(metadata, "Operator Approval") != task_id
            or request.target_project != "lavalamp"
            or request.repository != "alanua/Lavalamp"
            or request.source_repository != "alanua/Lavalamp"
            or request.source_issue != 13 or not request.recovery_worktree
            or len(request.allowed_files) != 17
            or any(_is_approved_runner_codex_metadata_untracked_path(name)
                   for name in request.allowed_files)
            or _declared_existing_pr_number(body) != 14):
        return blocked("recovery_identity_or_approval_mismatch")
    old = _declared_existing_pr_expected_head_sha(body)
    branch = _declared_existing_pr_expected_head_branch(body)
    if not old or branch != request.expected_branch:
        return blocked("existing_pr_binding_missing")
    if request.base_sha is None or request.worktree_root is None:
        return blocked("recovery_base_missing")
    original = request.worktree_root / _source_issue_slug(13, request.source_repository)
    raw_source = request.worktree_root / request.recovery_worktree
    # Do not resolve away a symlink before checking the registered path.
    if any(p.is_symlink() for p in (raw_source, *raw_source.parents)):
        return blocked("source_path_unsafe")
    try:
        source = _ensure_safe_target_project_issue_publish_worktree_path(request)
        reason = _verify_existing_wrong_base_recovery(
            path=source, retained_path=original, issue_number=13,
            source_repository=request.source_repository, target_repository=request.repository,
            branch=request.expected_branch, verified_base_sha=request.base_sha,
            allowed_files=request.allowed_files, base_ref="main")
        if reason:
            return blocked(reason)
        if any(p.is_symlink() for p in (original, *original.parents)):
            return blocked("original_path_unsafe")
        for args, expected in (
            (["rev-parse", "--show-toplevel"], str(original.resolve())),
            (["branch", "--show-current"], branch),
        ):
            code, value = run_command(["git", *args], cwd=original)
            if code or value.strip() != expected:
                return blocked("original_identity_unknown")
        code, value = run_command(["git", "remote", "get-url", "origin"], cwd=original)
        if code or not _remote_url_matches_project_repo(value, request.repository):
            return blocked("original_repository_mismatch")
        # Preserve both dirty versions using the original HEAD as their common base.
        # A differing staged version remains ambiguous and must fail closed.
        code, dirty, _ = _git_name_lines(["git", "diff", "--name-only", "HEAD", "--"], original)
        code2, staged, _ = _git_name_lines(["git", "diff", "--cached", "--name-only", "--"], original)
        if code or code2 or len(set(dirty) | set(staged)) != 2:
            return blocked("original_dirty_pair_unknown")
        packet = RegisteredWorktreeOverlayPacket(task_id, 13, branch, 14, branch, old,
                                                 tuple(sorted(request.allowed_files)))
        merged_blobs: dict[str, str] = {}
        for name in set(dirty) | set(staged):
            if (not _registered_worktree_overlay_safe_source_file(packet, original, name)
                    or not _registered_worktree_overlay_safe_source_file(packet, source, name)
                    or max((original / name).stat().st_size,
                           (source / name).stat().st_size) > 1_048_576):
                return blocked("conflicting_original_contents")
            code, _ = run_command(["git", "diff", "--quiet", "--", name], cwd=original)
            if name in staged and code != 0:
                return blocked("conflicting_original_index")
            if (original / name).read_bytes() != (source / name).read_bytes():
                code, entry = run_command(["git", "ls-tree", "HEAD", "--", name], cwd=original)
                fields = entry.split()
                if code or len(fields) != 4 or fields[:2] != ["100644", "blob"]:
                    return blocked("original_base_unknown")
                with tempfile.TemporaryDirectory(prefix="runner-source-merge-") as temporary:
                    root = Path(temporary)
                    ours, base_file, theirs = (root / n for n in ("ours", "base", "theirs"))
                    # cat-file through a binary stream avoids text decoding/newline changes.
                    with base_file.open("wb") as stream:
                        result = subprocess.run(
                            ["git", "cat-file", "blob", fields[2]], cwd=original,
                            stdout=stream, stderr=subprocess.PIPE, timeout=30, check=False)
                    if result.returncode or base_file.stat().st_size > 1_048_576:
                        return blocked("original_base_unknown")
                    ours.write_bytes((source / name).read_bytes())
                    theirs.write_bytes((original / name).read_bytes())
                    code, _ = run_command(["git", "merge-file", str(ours), str(base_file), str(theirs)], cwd=source)
                    if code:
                        return blocked("conflicting_original_contents")
                    code, blob = run_command(["git", "hash-object", "-w", "--no-filters", str(ours)], cwd=source)
                    if code or not _HEAD_SHA_RE.fullmatch(blob.strip()):
                        return blocked("merged_blob_failed")
                    merged_blobs[name] = blob.strip()
        for name in packet.allowed_files:
            if (not _registered_worktree_overlay_safe_source_file(packet, source, name)
                    or (source / name).stat().st_size > 1_048_576):
                return blocked("unsafe_source_file")
        binding = IssueWorktreeExistingPrPublishRequest(request.repository, 13, branch, 14,
                                                        old, branch, request.allowed_files)
        before = _registered_worktree_overlay_pr_state(binding, source)
        if not _registered_worktree_overlay_pr_state_shape_valid(before, strict_values=True):
            return blocked("pr_metadata_missing")
        # The old PR base and the newer recovery/main SHA are separate bindings.
        # Require an unambiguous common ancestor, rather than trusting metadata
        # or treating the recovery snapshot as the old PR's base.
        code, output = run_command(
            ["git", "merge-base", "--all", old, request.base_sha], cwd=source)
        merge_bases = output.split()
        pr_base = str(before["baseRefOid"]).lower()
        if code or merge_bases != [pr_base]:
            return blocked("existing_pr_merge_base_mismatch")
        reason, _, _, _ = _issue_worktree_publish_target_existing_pr_binding_reason(
            body, request, before, verified_base_sha=pr_base)
        if reason:
            return blocked(reason)
        if before.get("url") != "https://github.com/alanua/Lavalamp/pull/14":
            return blocked("pr_url_mismatch")
        lines.extend((f"target_repository={request.repository}", "pull_request=14",
                      f"verified_base_sha={request.base_sha}", f"existing_pr_base_sha={pr_base}",
                      f"target_head_sha={old}",
                      f"target_branch={branch}", "validated_publish_files_count=17"))
        specs = tuple(RegisteredWorktreeOverlaySourceSpec(name, merged_blobs.get(name))
                      for name in packet.allowed_files)
        candidate, reason = _overlay_registered_worktree_commit(packet, source, specs)
        if reason or candidate is None:
            return blocked(reason or "candidate_missing")
        code, parents = run_command(["git", "rev-list", "--parents", "-n", "1", candidate], cwd=source)
        if code or parents.split() != [candidate, old]:
            return blocked("candidate_parent_mismatch")
        code, _ = run_command(["git", "merge-base", "--is-ancestor", old, candidate], cwd=source)
        if code:
            return blocked("candidate_ancestry_mismatch")
        code, delta = _git_changed_files_between(old, candidate, source)
        code2, coverage = _git_changed_files_between(pr_base, candidate, source)
        prior = _existing_pr_publish_file_paths(before)
        if code or code2 or not delta <= request.allowed_files or not prior <= coverage:
            return blocked("candidate_coverage_mismatch")
        # Materialize only regular blobs into a bounded disposable source tree.
        code, tree = run_command(["git", "ls-tree", "-rl", candidate], cwd=source)
        rows = [row.split("\t", 1) for row in tree.splitlines()]
        if code or not rows or len(rows) > 10_000:
            return blocked("candidate_tree_unsafe")
        # Executable blobs are inherited only from the exact bound old PR tree.
        code, old_tree = run_command(["git", "ls-tree", "-rl", old], cwd=source)
        old_rows = [row.split("\t", 1) for row in old_tree.splitlines()]
        if code or not old_rows or any(len(row) != 2 for row in old_rows):
            return blocked("old_pr_tree_unknown")
        old_entries = {row[1]: row[0].split() for row in old_rows}
        total_bytes = 0
        for row in rows:
            fields = row[0].split()
            # The root ignore file may be carried over from the bound old PR,
            # but is never admitted as a new or changed candidate file.
            inherited_gitignore = (
                len(row) == 2 and row[1] == ".gitignore"
                and len(fields) == 4 and fields[:2] == ["100644", "blob"]
                and old_entries.get(row[1]) == fields
            )
            if (len(row) != 2 or len(fields) != 4
                    or fields[0] not in {"100644", "100755"} or fields[1] != "blob"
                    or not fields[3].isdigit()
                    or not (_safe_changed_file(row[1]) or inherited_gitignore)):
                return blocked("candidate_tree_unsafe")
            if fields[0] == "100755" and old_entries.get(row[1]) != fields:
                return blocked("candidate_tree_unsafe")
            total_bytes += int(fields[3])
        if total_bytes > 64 * 1024 * 1024:
            return blocked("candidate_tree_too_large")
        with tempfile.TemporaryDirectory(prefix="runner-source-ff-") as temporary:
            root = Path(temporary)
            index = root / "index"
            output = root / "source"
            output.mkdir()
            code, _ = _git_with_temporary_index(["git", "read-tree", candidate], source, index)
            if code:
                return blocked("candidate_checkout_failed")
            code, _ = _git_with_temporary_index(
                ["git", "checkout-index", "--all", f"--prefix={output}/"], source, index)
            if code:
                return blocked("candidate_checkout_failed")
            for name in packet.allowed_files:
                data = (output / name).read_bytes()
                lines.append(f"overlay_file={name} overlay_bytes={len(data)} overlay_sha256={hashlib.sha256(data).hexdigest()}")
            tests = sorted(name for name in packet.allowed_files
                           if name.startswith("tests/")
                           and name.endswith((".test.js", ".test.cjs", ".test.mjs")))
            if not tests or len(tests) > 17:
                return blocked("focused_tests_missing")
            code, result = run_command(
                ["node", "--test", "--test-reporter=tap", *tests], cwd=output, timeout=120)
            totals = re.findall(r"(?m)^# tests (\d+)\s*$", result)
            passes = re.findall(r"(?m)^# pass (\d+)\s*$", result)
            if (code or len(totals) != 1 or len(passes) != 1
                    or int(totals[0]) == 0 or totals != passes
                    or any(re.findall(rf"(?m)^# {key} (\d+)\s*$", result) != ["0"]
                           for key in ("fail", "cancelled", "skipped", "todo"))
                    or re.search(r"(?m)^not ok\b", result)):
                return blocked("focused_tests_unsafe")
            lines.append(f"focused_tests_passed={totals[0]}")
        # Refresh metadata and exact refs immediately before the non-forced push.
        if _registered_worktree_overlay_pr_state(binding, source) != before:
            return blocked("pr_drift")
        for ref, expected in (("main", request.base_sha), (branch, old)):
            code, remote = run_command(["git", "ls-remote", "--exit-code", "origin", f"refs/heads/{ref}"], cwd=source)
            if code or remote.split() != [expected, f"refs/heads/{ref}"]:
                return blocked("remote_branch_changed")
        code, _ = run_command(["git", "push", "origin", f"{candidate}:refs/heads/{branch}"], cwd=source)
        if code:
            return blocked("non_fast_forward_or_push_failed")
        push_completed = True
        code, remote = run_command(
            ["git", "ls-remote", "--exit-code", "origin", f"refs/heads/{branch}"], cwd=source)
        if code or remote.split() != [candidate, f"refs/heads/{branch}"]:
            return blocked("post_push_remote_head_mismatch")
        for attempt in range(1, POST_PUSH_PR_HEAD_PROPAGATION_MAX_ATTEMPTS + 1):
            after = _registered_worktree_overlay_pr_state(binding, source)
            # Only an exact pre-push snapshot is evidence of propagation lag.
            # Any simultaneous identity, state, base or coverage drift fails closed.
            if after == before:
                if attempt == POST_PUSH_PR_HEAD_PROPAGATION_MAX_ATTEMPTS:
                    return blocked("post_push_pr_head_propagation_exhausted")
                time.sleep(POST_PUSH_PR_HEAD_PROPAGATION_BACKOFF_SECONDS)
                continue
            reason = _registered_worktree_overlay_post_push_block_reason(binding, before, after, candidate)
            stable_before = {k: v for k, v in before.items() if k not in {"headRefOid", "files"}}
            stable_after = {k: v for k, v in after.items() if k not in {"headRefOid", "files"}}
            if reason or stable_after != stable_before or _existing_pr_publish_file_paths(after) != coverage:
                return blocked(reason or "post_push_metadata_or_coverage_mismatch")
            break
        lines.append("push_completed=true")
        lines.extend((f"pushed_head_sha={candidate}", f"parent_sha={old}", "publication=verified"))
        return _maintenance_report("DONE", task_id, lines, "met")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return blocked("source_or_pr_lookup_unavailable")


def publish_target_project_issue_worktree_pr(body: str) -> str:
    return _issue_worktree_publish_validated_report(
        body,
        PUBLISH_TARGET_PROJECT_ISSUE_WORKTREE_PR,
        publish=True,
        target_project_route=True,
    )


def home_edge_01_read_only_diagnostic() -> str:
    task_id = HOME_EDGE_01_READ_ONLY_DIAGNOSTIC
    from core.home_edge.diagnostics import compact_status, run_audited_home_edge_command

    artifact = run_audited_home_edge_command(
        "diagnostic",
        artifact_path=Path(tempfile.gettempdir())
        / "skeleton-home-edge"
        / "home-edge-01-diagnostic.latest.json",
    )
    compact = compact_status(artifact)
    summary = artifact.get("summary") if isinstance(artifact, dict) else None
    gateway = summary.get("gateway") if isinstance(summary, dict) else None
    modem = summary.get("modem") if isinstance(summary, dict) else None
    registered = modem.get("registered_expectation") if isinstance(modem, dict) else None
    status_lines = [
        "inventory_schema=home_edge_diagnostic_v2",
        "report_mode=read_only_lightweight",
        f"node_id={compact['node']}",
        f"gateway_status={gateway.get('status', 'unverified') if isinstance(gateway, dict) else 'unverified'}",
        f"route_status={compact['route_status']}",
        f"tailscale_status={compact['tailscale_status']}",
        f"modem_status={compact['modem_status']}",
        "usb_modem_health_requirement=false",
        f"internet_path_expectation={registered.get('internet_path', 'default_gateway') if isinstance(registered, dict) else 'default_gateway'}",
        f"gateway_modem_internals={registered.get('gateway_modem_internals', 'not_observed_by_home_edge') if isinstance(registered, dict) else 'not_observed_by_home_edge'}",
        "next_operator_action=none_for_healthy_transport",
        "diagnostic_count=1",
    ]
    success = (
        isinstance(gateway, dict)
        and gateway.get("status") == "ready"
        and compact["route_status"] == "unchanged"
        and compact["tailscale_status"] == "healthy"
    )
    return _maintenance_report(
        "DONE" if success else "NEEDS_OPERATOR",
        task_id,
        status_lines,
        "met" if success else "not_met",
    )


def home_edge_01_lan_inventory_read_only() -> str:
    task_id = HOME_EDGE_01_LAN_INVENTORY_READ_ONLY
    from core.home_edge.diagnostics import run_audited_home_edge_command

    result = run_audited_home_edge_command(
        "lan_inventory",
        artifact_path=Path(tempfile.gettempdir())
        / "skeleton-home-edge"
        / "home-edge-01-lan-inventory.private.json",
    )
    aggregate = result.get("aggregate") if isinstance(result, dict) else None
    data = aggregate if isinstance(aggregate, dict) else {}
    category_counts = data.get("service_category_counts")
    categories = category_counts if isinstance(category_counts, dict) else {}
    risk_flags = data.get("risk_flags")
    risks = risk_flags if isinstance(risk_flags, list) else ["invalid_aggregate"]
    category_value = ",".join(
        f"{key}:{categories[key]}" for key in sorted(categories)
    ) or "none"
    risk_value = ",".join(sorted(str(item) for item in risks)) or "none"
    status_lines = [
        "inventory_schema=home_edge_lan_inventory_v1",
        "report_mode=explicit_read_only",
        f"node_id={result.get('node_id', 'home-edge-01') if isinstance(result, dict) else 'home-edge-01'}",
        f"device_count={data.get('device_count', 0)}",
        f"responsive_count={data.get('responsive_count', 0)}",
        f"gateway_presence={data.get('gateway_presence', 'unverified')}",
        f"service_category_counts={category_value}",
        f"risk_flags={risk_value}",
        "private_details=private_runtime_artifact_only",
        "diagnostic_count=1",
    ]
    observed = isinstance(result, dict) and result.get("status") == "observed"
    return _maintenance_report(
        "DONE" if observed else "NEEDS_OPERATOR",
        task_id,
        status_lines,
        "met" if observed else "not_met",
    )


def home_edge_audit_persist_v1(body: str) -> str:
    task_id = HOME_EDGE_AUDIT_PERSIST_V1
    try:
        from core.home_edge.audit_persist import persist_home_edge_runtime_audit

        packet = _home_edge_audit_packet_from_body(body)
        runtime_audit = packet.get("runtime_audit")
        if not isinstance(runtime_audit, dict):
            return _maintenance_report(
                "BLOCKED",
                task_id,
                ["reason=runtime_audit_payload_missing"],
                "not_met",
            )
        receipt = persist_home_edge_runtime_audit(runtime_audit)
        verification = receipt.get("verification")
        if not isinstance(verification, dict):
            raise RuntimeError("home edge audit verification missing")
        return _maintenance_report(
            "DONE",
            task_id,
            [
                f"operation_id={receipt['operation_id']}",
                f"audit_id={receipt['audit_id']}",
                f"audit_persist_status={receipt['status']}",
                f"payload_hash={receipt['payload_hash']}",
                f"semantic_record_count={verification['canonical_record_count']}",
                f"sqlite_metadata_count={verification['sqlite_metadata_count']}",
                f"sqlite_state_count={verification['sqlite_state_count']}",
                f"sqlite_history_count={verification['sqlite_history_count']}",
                f"replay_status={receipt['idempotency_classification']}",
                "conflict_status=fail_closed",
                "rollback_status=retry_recovery",
                "next_operator_action=none",
            ],
            "met",
        )
    except Exception as exc:  # noqa: BLE001 - maintenance reports must fail closed.
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                f"reason={type(exc).__name__}",
                "audit_persist_status=blocked",
                "rollback_status=no_mutation_or_retry_recovery",
            ],
            "not_met",
        )


def home_edge_01_debian_media_bootstrap_v1(body: str) -> str:
    task_id = HOME_EDGE_01_DEBIAN_MEDIA_BOOTSTRAP_V1
    try:
        from core.skeleton_media_bridge import load_media_module

        media_bootstrap = load_media_module("home_edge.debian_media_bootstrap")
        execute_debian_media_bootstrap_task = (
            media_bootstrap.execute_debian_media_bootstrap_task
        )
        receipt_status_lines = media_bootstrap.receipt_status_lines
        success_criteria_met = media_bootstrap.success_criteria_met

        registered_sha = _read_exact_git_sha("main")
        github_sha = _read_exact_git_sha("origin/main")
        receipt = execute_debian_media_bootstrap_task(
            body,
            registered_clean_main_sha=registered_sha,
            github_main_sha=github_sha,
        )
        success = success_criteria_met(receipt)
        return _maintenance_report(
            "DONE" if success else "BLOCKED",
            task_id,
            receipt_status_lines(receipt),
            "met" if success else "not_met",
        )
    except ValueError as exc:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"reason={exc}"],
            "not_met",
        )
    except Exception:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=debian_media_bootstrap_failed_closed"],
            "not_met",
        )


def home_edge_01_post_migration_reconcile_v1(body: str) -> str:
    task_id = HOME_EDGE_01_POST_MIGRATION_RECONCILE_V1
    try:
        from core.home_edge.post_migration_reconcile import (
            execute_post_migration_reconcile_task,
            receipt_status_lines,
            success_criteria_met,
        )

        registered_sha = _read_exact_git_sha("main")
        github_sha = _read_exact_git_sha("origin/main")
        receipt = execute_post_migration_reconcile_task(
            body,
            registered_clean_main_sha=registered_sha,
            github_main_sha=github_sha,
        )
        success = success_criteria_met(receipt)
        return _maintenance_report(
            "DONE" if success else "BLOCKED",
            task_id,
            receipt_status_lines(receipt),
            "met" if success else "not_met",
        )
    except ValueError as exc:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"reason={exc}"],
            "not_met",
        )
    except Exception:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=post_migration_reconcile_failed_closed"],
            "not_met",
        )


def home_edge_01_media_source_snapshot_v1(body: str) -> str:
    task_id = HOME_EDGE_01_MEDIA_SOURCE_SNAPSHOT_V1
    try:
        from core.skeleton_media_bridge import load_media_module

        media_snapshot = load_media_module("home_edge.media_source_snapshot")
        execute_media_source_snapshot_task = (
            media_snapshot.execute_media_source_snapshot_task
        )
        receipt_status_lines = media_snapshot.receipt_status_lines
        success_criteria_met = media_snapshot.success_criteria_met

        registered_sha = _read_exact_git_sha("main")
        github_sha = _read_exact_git_sha("origin/main")
        receipt = execute_media_source_snapshot_task(
            body,
            registered_clean_main_sha=registered_sha,
            github_main_sha=github_sha,
        )
        success = success_criteria_met(receipt)
        return _maintenance_report(
            "DONE" if success else "BLOCKED",
            task_id,
            receipt_status_lines(receipt),
            "met" if success else "not_met",
        )
    except ValueError as exc:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"reason={exc}"],
            "not_met",
        )
    except Exception:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=media_source_snapshot_failed_closed"],
            "not_met",
        )


_HOME_EDGE_ESP_LAB_STAGE1_ACTIVATION_INPUT_FIELDS = frozenset(
    (
        "Mode",
        "Maintenance Task ID",
        "Repository",
        "Expected Main SHA",
        "Target",
        "Operator Approval",
    )
)


def _home_edge_esp_lab_stage1_activation_input(
    body: str,
) -> tuple[dict[str, str] | None, str | None]:
    parsed: dict[str, str] = {}
    metadata = (body or "").strip()
    if not metadata:
        return None, "esp_lab_stage1_activation_required_input_missing"
    for raw_line in metadata.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(
            r"(?P<field>[A-Za-z][A-Za-z0-9 ]*):\s*(?P<value>\S(?:.*\S)?)",
            line,
        )
        if match is None:
            return None, "esp_lab_stage1_activation_noncanonical_input"
        field = match.group("field")
        if field not in _HOME_EDGE_ESP_LAB_STAGE1_ACTIVATION_INPUT_FIELDS:
            return None, "esp_lab_stage1_activation_unknown_input_field"
        if field in parsed:
            return None, "esp_lab_stage1_activation_duplicate_input_field"
        parsed[field] = match.group("value")
    if set(parsed) != _HOME_EDGE_ESP_LAB_STAGE1_ACTIVATION_INPUT_FIELDS:
        return None, "esp_lab_stage1_activation_required_input_missing"
    if parsed["Mode"] != RUNTIME_MAINTENANCE_MODE:
        return None, "esp_lab_stage1_activation_mode_mismatch"
    if parsed["Maintenance Task ID"] != HOME_EDGE_01_ESP_LAB_STAGE1_ACTIVATION_V1:
        return None, "esp_lab_stage1_activation_task_id_mismatch"
    if parsed["Repository"] != REPO:
        return None, "esp_lab_stage1_activation_repository_mismatch"
    if re.fullmatch(r"[0-9a-f]{40}", parsed["Expected Main SHA"]) is None:
        return None, "esp_lab_stage1_activation_expected_main_sha_invalid"
    if parsed["Target"] != "home-edge-01":
        return None, "esp_lab_stage1_activation_target_mismatch"
    if (
        parsed["Operator Approval"]
        != HOME_EDGE_ESP_LAB_STAGE1_ACTIVATION_OPERATOR_APPROVAL
    ):
        return None, "esp_lab_stage1_activation_operator_approval_mismatch"
    return parsed, None


def _home_edge_esp_lab_stage1_activation_result_lines(
    result: Mapping[str, object],
) -> list[str]:
    lines: list[str] = []
    for key in (
        "schema",
        "runtime_state",
        "source_sha",
        "candidate_count",
        "device_canary",
        "dependency_installed_by_operation",
        "idempotent_reuse",
        "reason",
    ):
        value = result.get(key)
        if isinstance(value, bool):
            lines.append(f"{key}={str(value).lower()}")
        elif isinstance(value, int) and not isinstance(value, bool):
            lines.append(f"{key}={value}")
        elif isinstance(value, str):
            lines.append(f"{key}={value}")
    return lines


def home_edge_01_esp_lab_stage1_activation_v1(body: str) -> str:
    task_id = HOME_EDGE_01_ESP_LAB_STAGE1_ACTIVATION_V1
    parsed, reason = _home_edge_esp_lab_stage1_activation_input(body)
    if reason is not None or parsed is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"reason={reason or 'esp_lab_stage1_activation_invalid_input'}"],
            "not_met",
        )

    registered_checkout, status_lines, preflight_report = _mempalace_runtime_smoke_preflight(
        task_id
    )
    if preflight_report is not None or registered_checkout is None:
        return preflight_report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=registered_skeleton_checkout_unavailable"],
            "not_met",
        )

    checkout_path = registered_checkout.checkout_path
    head_sha, failure_report = _read_skeleton_sha(
        task_id,
        checkout_path,
        "HEAD",
        status_lines,
        "esp_lab_activation_read_checkout_head",
    )
    if failure_report is not None or head_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=esp_lab_activation_checkout_head_unavailable"],
            "not_met",
        )
    origin_main_sha, failure_report = _read_skeleton_sha(
        task_id,
        checkout_path,
        "origin/main",
        status_lines,
        "esp_lab_activation_read_origin_main",
    )
    if failure_report is not None or origin_main_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=esp_lab_activation_origin_main_unavailable"],
            "not_met",
        )

    expected_main_sha = parsed["Expected Main SHA"].lower()
    if head_sha != expected_main_sha or origin_main_sha != expected_main_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=esp_lab_activation_expected_main_sha_mismatch"],
            "not_met",
        )

    result = activate_esp_lab_stage1(repo_root=checkout_path)
    success = result.get("status") == "DONE"
    return _maintenance_report(
        "DONE" if success else "BLOCKED",
        task_id,
        [*status_lines, *_home_edge_esp_lab_stage1_activation_result_lines(result)],
        "met" if success else "not_met",
    )


_HOME_EDGE_ESP_LAB_STAGE1_SIGNER_INPUT_FIELDS = frozenset(
    (
        "Mode",
        "Maintenance Task ID",
        "Repository",
        "Expected Main SHA",
        "Target",
        "Operator Approval",
    )
)


def _home_edge_esp_lab_stage1_signer_input(
    body: str,
) -> tuple[dict[str, str] | None, str | None]:
    parsed: dict[str, str] = {}
    metadata = (body or "").strip()
    if not metadata:
        return None, "signer_install_required_input_missing"
    for raw_line in metadata.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(
            r"(?P<field>[A-Za-z][A-Za-z0-9 ]*):\s*(?P<value>\S(?:.*\S)?)",
            line,
        )
        if match is None:
            return None, "signer_install_noncanonical_input"
        field = match.group("field")
        if field not in _HOME_EDGE_ESP_LAB_STAGE1_SIGNER_INPUT_FIELDS:
            return None, "signer_install_unknown_input_field"
        if field in parsed:
            return None, "signer_install_duplicate_input_field"
        parsed[field] = match.group("value")
    if set(parsed) != _HOME_EDGE_ESP_LAB_STAGE1_SIGNER_INPUT_FIELDS:
        return None, "signer_install_required_input_missing"
    if parsed["Mode"] != RUNTIME_MAINTENANCE_MODE:
        return None, "signer_install_mode_mismatch"
    if parsed["Maintenance Task ID"] != HOME_EDGE_01_ESP_LAB_STAGE1_SIGNER_INSTALL_V1:
        return None, "signer_install_task_id_mismatch"
    if parsed["Repository"] != REPO:
        return None, "signer_install_repository_mismatch"
    if re.fullmatch(r"[0-9a-f]{40}", parsed["Expected Main SHA"]) is None:
        return None, "signer_install_expected_main_sha_invalid"
    if parsed["Target"] != "runner-controller":
        return None, "signer_install_target_mismatch"
    if parsed["Operator Approval"] != HOME_EDGE_ESP_LAB_STAGE1_SIGNER_OPERATOR_APPROVAL:
        return None, "signer_install_operator_approval_mismatch"
    return parsed, None


def _repository_maintenance_result_receipt(report: str) -> dict[str, object] | None:
    marker = "Receipt:\n"
    if marker not in report:
        return None
    try:
        parsed = json.loads(report.split(marker, 1)[1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _home_edge_esp_lab_stage1_signer_receipt_valid(
    receipt: dict[str, object],
) -> bool:
    status = receipt.get("status")
    reason = receipt.get("reason")
    installer_sha256 = receipt.get("installer_sha256")
    if status not in {"DONE", "NEEDS_OPERATOR"}:
        return False
    if not isinstance(reason, str) or re.fullmatch(r"[A-Z0-9_]{1,80}", reason) is None:
        return False
    if (
        receipt.get("maintenance_task_id")
        != HOME_EDGE_01_ESP_LAB_STAGE1_SIGNER_INSTALL_V1
        or receipt.get("repository") != REPO
        or not isinstance(receipt.get("expected_main_sha"), str)
        or re.fullmatch(r"[0-9a-f]{40}", str(receipt.get("expected_main_sha"))) is None
        or receipt.get("target") != "runner-controller"
        or receipt.get("source_blob") != HOME_EDGE_ESP_LAB_STAGE1_SIGNER_INSTALLER_BLOB
        or receipt.get("activation_executed") is not False
        or receipt.get("private_evidence_exposed") is not False
    ):
        return False
    if installer_sha256 is not None and (
        not isinstance(installer_sha256, str)
        or re.fullmatch(r"[0-9a-f]{64}", installer_sha256) is None
    ):
        return False
    if receipt.get("protected_copy_verified") not in {True, False}:
        return False
    if receipt.get("installed_artifacts_verified") not in {True, False}:
        return False
    if status == "DONE":
        return (
            receipt.get("protected_copy_verified") is True
            and receipt.get("installed_artifacts_verified") is True
        )
    return True


def home_edge_01_esp_lab_stage1_signer_install_v1(body: str) -> str:
    task_id = HOME_EDGE_01_ESP_LAB_STAGE1_SIGNER_INSTALL_V1
    parsed, reason = _home_edge_esp_lab_stage1_signer_input(body)
    if reason is not None or parsed is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"reason={reason or 'signer_install_invalid_input'}"],
            "not_met",
        )

    registered_checkout, status_lines, preflight_report = _mempalace_runtime_smoke_preflight(
        task_id
    )
    if preflight_report is not None or registered_checkout is None:
        return preflight_report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=registered_skeleton_checkout_unavailable"],
            "not_met",
        )
    checkout_path = registered_checkout.checkout_path

    head_sha, failure_report = _read_skeleton_sha(
        task_id,
        checkout_path,
        "HEAD",
        status_lines,
        "signer_install_read_checkout_head",
    )
    if failure_report is not None or head_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=signer_install_checkout_head_unavailable"],
            "not_met",
        )
    origin_main_sha, failure_report = _read_skeleton_sha(
        task_id,
        checkout_path,
        "origin/main",
        status_lines,
        "signer_install_read_origin_main",
    )
    if failure_report is not None or origin_main_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=signer_install_origin_main_unavailable"],
            "not_met",
        )

    try:
        registered_main_sha = _read_exact_git_sha("main")
        github_main_sha = _read_exact_git_sha("origin/main")
    except ValueError as exc:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"reason={str(exc)}"],
            "not_met",
        )

    code, executor_report = _execute_home_edge_esp_lab_stage1_signer_install(
        expected_main_sha=parsed["Expected Main SHA"],
        registered_clean_main_sha=registered_main_sha,
        github_main_sha=github_main_sha,
        checkout_path=checkout_path,
        checkout_head_sha=head_sha,
        checkout_origin_main_sha=origin_main_sha,
    )
    receipt = _repository_maintenance_result_receipt(executor_report)
    if (
        code != 0
        or receipt is None
        or not _home_edge_esp_lab_stage1_signer_receipt_valid(receipt)
    ):
        return _maintenance_report(
            "NEEDS_OPERATOR",
            task_id,
            [*status_lines, "reason=signer_install_executor_failed_closed"],
            "not_met",
        )

    result_status = str(receipt.get("status") or "NEEDS_OPERATOR")
    public_lines = [
        *status_lines,
        f"expected_main_sha={receipt.get('expected_main_sha')}",
        f"repository={receipt.get('repository')}",
        f"target={receipt.get('target')}",
        f"source_blob={receipt.get('source_blob')}",
        f"protected_copy_verified={str(receipt.get('protected_copy_verified') is True).lower()}",
        f"installed_artifacts_verified={str(receipt.get('installed_artifacts_verified') is True).lower()}",
        f"activation_executed={str(receipt.get('activation_executed') is True).lower()}",
        f"private_evidence_exposed={str(receipt.get('private_evidence_exposed') is True).lower()}",
        f"reason={receipt.get('reason', 'SIGNER_INSTALL_FAILED')}",
    ]
    if isinstance(receipt.get("installer_sha256"), str):
        public_lines.insert(5, f"installer_sha256={receipt['installer_sha256']}")
    success = result_status == "DONE" and receipt.get("installed_artifacts_verified") is True
    return _maintenance_report(
        "DONE" if success else "NEEDS_OPERATOR",
        task_id,
        public_lines,
        "met" if success else "not_met",
    )


def _read_exact_git_sha(ref: str) -> str:
    code, output = run_command(["git", "rev-parse", f"{ref}^{{commit}}"], cwd=ROOT)
    sha = output.strip().splitlines()[0] if output.strip() else ""
    if code != 0 or re.fullmatch(r"[0-9a-f]{40}", sha) is None:
        raise ValueError(f"{ref.replace('/', '_')}_sha_unavailable")
    return sha


def _home_edge_audit_packet_from_body(body: str) -> dict[str, object]:
    block = extract_task_block(body)
    if block is None:
        raise ValueError("runtime audit task block missing")
    parsed = json.loads(block)
    if not isinstance(parsed, dict):
        raise ValueError("runtime audit task block must be a JSON object")
    if parsed.get("operation_id") != HOME_EDGE_AUDIT_PERSIST_V1:
        raise ValueError("runtime audit operation_id mismatch")
    if parsed.get("device_id") != "home_edge_01":
        raise ValueError("runtime audit device_id mismatch")
    if parsed.get("execution_node") != "home-edge-01":
        raise ValueError("runtime audit execution_node mismatch")
    if parsed.get("approval_gate") != "operator_approval_required":
        raise ValueError("runtime audit approval gate mismatch")
    return parsed


def _hermes_memory_gateway_smoke_packet(
    operation: str,
    parameters: dict[str, object],
    *,
    namespace: str = HERMES_MEMORY_GATEWAY_SMOKE_NAMESPACE,
    project_id: str = HERMES_MEMORY_GATEWAY_SMOKE_PROJECT_ID,
    task_id: str = "hermes-memory-gateway-smoke",
) -> dict[str, object]:
    return _executor_hermes_memory_gateway_smoke_packet(
        operation,
        parameters,
        namespace=namespace,
        project_id=project_id,
        task_id=task_id,
    )


def _hermes_memory_gateway_smoke_report_lines() -> list[str]:
    return _executor_hermes_memory_gateway_smoke_report_lines()


def _hermes_memory_gateway_smoke_failure(task_id: str, token: str) -> str:
    return _executor_hermes_memory_gateway_smoke_failure(
        task_id, token, maintenance_report=_maintenance_report
    )


def _hermes_memory_gateway_smoke_validate_common(
    result: object,
    *,
    operation: str,
    expected_status: str,
) -> tuple[dict[str, object] | None, str | None]:
    return _executor_hermes_memory_gateway_smoke_validate_common(
        result,
        operation=operation,
        expected_status=expected_status,
    )


def _hermes_memory_gateway_smoke_validate_isolation(
    result: object,
    *,
    expected_reason: str,
) -> str | None:
    return _executor_hermes_memory_gateway_smoke_validate_isolation(
        result,
        expected_reason=expected_reason,
    )


def _hermes_memory_gateway_smoke_bounded_count(value: object) -> bool:
    return _executor_hermes_memory_gateway_smoke_bounded_count(value)


def _hermes_memory_gateway_smoke_bounded_ref(value: object) -> bool:
    return _executor_hermes_memory_gateway_smoke_bounded_ref(value)


def _hermes_memory_gateway_smoke_validate_payload(
    result: dict[str, object], operation: str
) -> str | None:
    return _executor_hermes_memory_gateway_smoke_validate_payload(result, operation)


def _hermes_memory_gateway_smoke_exact_summary(
    result: dict[str, object],
) -> dict[str, object]:
    return _executor_hermes_memory_gateway_smoke_exact_summary(result)


def _hermes_memory_gateway_smoke_proposal(
    exact_summary: dict[str, object],
) -> dict[str, object]:
    return _executor_hermes_memory_gateway_smoke_proposal(exact_summary)


def _hermes_memory_gateway_smoke_run_and_validate(
    gateway: MemoryGateway,
    operation: str,
    parameters: dict[str, object],
    *,
    expected_status: str = "DRY_RUN_OK",
) -> tuple[dict[str, object] | None, str | None]:
    return _executor_hermes_memory_gateway_smoke_run_and_validate(
        gateway,
        operation,
        parameters,
        expected_status=expected_status,
        run_task_packet=run_hermes_memory_task_packet,
    )


def hermes_memory_gateway_smoke() -> str:
    return _execute_hermes_memory_gateway_smoke(
        task_id=HERMES_MEMORY_GATEWAY_SMOKE,
        maintenance_report=_maintenance_report,
        gateway_factory=MemoryGateway,
        capability_token_factory=capability_token,
        run_task_packet=run_hermes_memory_task_packet,
    )


def _mempalace_runtime_smoke_reject_issue_input(
    body: str,
) -> str | None:
    return _executor_reject_mempalace_runtime_smoke_issue_input(
        body,
        runtime_maintenance_mode=RUNTIME_MAINTENANCE_MODE,
        task_id=MEMPALACE_SYNTHETIC_RUNTIME_SMOKE,
    )


def _mempalace_runtime_smoke_preflight(
    task_id: str,
) -> tuple[RegisteredProjectCheckout | None, list[str], str | None]:
    registered_checkout, report = _registered_skeleton_checkout(task_id)
    if report is not None or registered_checkout is None:
        return None, [], report

    checkout_path = registered_checkout.checkout_path
    status_lines = list(registered_checkout.status_lines)
    present_report = _verify_skeleton_checkout_present(task_id, registered_checkout)
    if present_report is not None:
        return None, status_lines, present_report

    origin_report = _read_skeleton_origin(task_id, registered_checkout, status_lines)
    if origin_report is not None:
        return None, status_lines, origin_report

    branch_report = _read_skeleton_current_branch(task_id, checkout_path, status_lines)
    if branch_report is not None:
        return None, status_lines, branch_report

    clean_report = _read_skeleton_clean_state(task_id, checkout_path, status_lines)
    if clean_report is not None:
        return None, status_lines, clean_report

    fetch_report = _fetch_skeleton_origin_main(task_id, checkout_path, status_lines)
    if fetch_report is not None:
        return None, status_lines, fetch_report

    head_sha, failure_report = _read_skeleton_sha(
        task_id, checkout_path, "HEAD", status_lines, "read_checkout_head"
    )
    if failure_report is not None or head_sha is None:
        return None, status_lines, failure_report
    origin_main_sha, failure_report = _read_skeleton_sha(
        task_id, checkout_path, "origin/main", status_lines, "read_origin_main"
    )
    if failure_report is not None or origin_main_sha is None:
        return None, status_lines, failure_report
    if head_sha != origin_main_sha:
        return None, status_lines, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_not_current_main"],
            "not_met",
        )
    return registered_checkout, status_lines, None


def _mempalace_benchmark_output_has_private_marker(
    output: str,
) -> bool:
    return _executor_mempalace_benchmark_output_has_private_marker(
        output,
        private_markers=MEMPALACE_SYNTHETIC_PRIVATE_MARKERS,
    )


def _parse_mempalace_benchmark_json(
    output: str,
) -> tuple[dict[str, object] | None, str | None]:
    return _executor_parse_mempalace_benchmark_json(output)


def _validate_mempalace_benchmark_report(
    report: dict[str, object],
) -> str | None:
    return _executor_validate_mempalace_benchmark_report(
        report,
        expected_schema=MEMPALACE_SYNTHETIC_BENCHMARK_SCHEMA,
        expected_namespace=MEMPALACE_SYNTHETIC_NAMESPACE,
        expected_project_id=MEMPALACE_SYNTHETIC_PROJECT_ID,
        required_stable_reasons=(
            MEMPALACE_SYNTHETIC_REQUIRED_STABLE_REASONS
        ),
    )


def mempalace_synthetic_runtime_smoke(body: str) -> str:
    return _execute_mempalace_synthetic_runtime_smoke(
        body,
        task_id=MEMPALACE_SYNTHETIC_RUNTIME_SMOKE,
        reject_issue_input=(
            _mempalace_runtime_smoke_reject_issue_input
        ),
        preflight=_mempalace_runtime_smoke_preflight,
        output_has_private_marker=(
            _mempalace_benchmark_output_has_private_marker
        ),
        parse_benchmark_json=_parse_mempalace_benchmark_json,
        validate_benchmark_report=(
            _validate_mempalace_benchmark_report
        ),
        run_command=run_command,
        maintenance_report=_maintenance_report,
        timeout_seconds=(
            MEMPALACE_SYNTHETIC_BENCHMARK_TIMEOUT_SECONDS
        ),
    )


def _control_recovery_packet_from_body(body: str) -> Mapping[str, Any]:
    packet: dict[str, Any] = {"schema": CONTROL_RECOVERY_SCHEMA}
    task_fields = _shadow_task_block_mapping(body)
    for key in (
        "schema",
        "failure_class",
        "failure_key",
        "status",
        "reason",
        "max_attempts",
        "backoff_seconds",
        "command",
        "commands",
        "path",
        "package",
        "packages",
        "version",
        "model",
        "service",
        "script",
        "shell",
        "protected_merge",
        "new_authority",
        "actions",
        "canaries",
    ):
        if key in task_fields:
            packet[key] = task_fields[key]
    for field, key in (
        ("Failure Class", "failure_class"),
        ("Failure Key", "failure_key"),
        ("Status", "status"),
        ("Reason", "reason"),
        ("Max Attempts", "max_attempts"),
        ("Backoff Seconds", "backoff_seconds"),
    ):
        if key in packet:
            continue
        value = _body_field_or_yaml_value(body, field, key)
        if value is not None:
            packet[key] = value
    for key in ("max_attempts", "backoff_seconds"):
        value = packet.get(key)
        if isinstance(value, str) and value.isdecimal():
            packet[key] = int(value)
    return packet


def _control_recovery_status_line(key: str, value: object) -> str | None:
    if isinstance(value, bool):
        rendered = "true" if value else "false"
    elif isinstance(value, int) and not isinstance(value, bool):
        rendered = str(value)
    elif isinstance(value, str):
        rendered = value
    elif value is None:
        rendered = "none"
    elif isinstance(value, list) and all(isinstance(item, str) for item in value):
        rendered = ",".join(value) or "none"
    else:
        return None
    return f"{key}={rendered}"


def control_plane_self_healing_recovery(body: str, workdir: str) -> str:
    task_id = CONTROL_PLANE_SELF_HEALING_RECOVERY
    packet = _control_recovery_packet_from_body(body)
    executor = RegisteredMaintenanceExecutor(dispatch_runtime_maintenance_task, workdir)

    def run_action(action_id: str) -> str:
        if action_id == "issue_runner_continue":
            return _maintenance_report(
                "DONE",
                task_id,
                [
                    "action=issue_runner_continue",
                    "reason=github_actions_lane_isolated",
                ],
                "met",
            )
        return executor.run(action_id, body)

    def run_canary(canary_id: str) -> bool:
        if canary_id == "codegen_read_only_canary":
            report = run_action(canary_id)
            return maintenance_report_is_done(report)
        if canary_id == "registered_checkout_freshness_canary":
            report = run_action(canary_id)
            return maintenance_report_is_done(report)
        return False

    receipt = execute_recovery_packet(
        packet,
        store=RecoveryStore(control_recovery_db_path()),
        now=int(time.time()),
        action_executor=run_action,
        canary_executor=run_canary,
    )
    receipt_status = str(receipt.get("status") or "NEEDS_OPERATOR")
    if receipt_status == "RECOVERED":
        report_status = "DONE"
        success = "met"
    elif receipt_status == "NEEDS_OPERATOR":
        report_status = "NEEDS_OPERATOR"
        success = "not_met"
    else:
        report_status = "BLOCKED"
        success = "not_met"
    status_lines = [
        line
        for key in (
            "schema",
            "status",
            "reason",
            "failure_class",
            "failure_key",
            "attempt",
            "next_retry_at",
            "actions_executed",
            "canaries_executed",
            "evidence_ref",
            "needs_operator_notification",
        )
        if (line := _control_recovery_status_line(key, receipt.get(key))) is not None
    ]
    status_lines.append("telegram_notifications=0")
    return _maintenance_report(report_status, task_id, status_lines, success)



_GMAIL_READONLY_CANARY_INPUT_FIELDS = frozenset(
    (
        "Mode",
        "Maintenance Task ID",
        "Repository",
        "Expected Main SHA",
        "Account Alias",
    )
)
_GMAIL_READONLY_CANARY_REQUIRED_FIELDS = _GMAIL_READONLY_CANARY_INPUT_FIELDS
_GMAIL_READONLY_CANARY_PUBLIC_RECEIPT_FIELDS = (
    "maintenance_task_id",
    "account_alias",
    "credential_binding_status",
    "oauth_refresh_status",
    "gmail_readonly_status",
    "probed_message_count",
    "mutation_attempted",
    "content_exposed",
    "stable_reason",
    "success_criteria",
)


def _gmail_readonly_canary_input(
    body: str,
) -> tuple[dict[str, str] | None, str | None]:
    metadata = (body or "").strip()
    if "```" in metadata:
        return None, "gmail_readonly_canary_fenced_input_not_allowed"

    parsed: dict[str, str] = {}
    for raw_line in metadata.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(
            r"(?P<field>[A-Za-z][A-Za-z0-9 ]*):\s*(?P<value>\S(?:.*\S)?)",
            line,
        )
        if match is None:
            return None, "gmail_readonly_canary_noncanonical_input"
        field = match.group("field")
        if field not in _GMAIL_READONLY_CANARY_INPUT_FIELDS:
            return None, "gmail_readonly_canary_unknown_input_field"
        if field in parsed:
            return None, "gmail_readonly_canary_duplicate_input_field"
        parsed[field] = match.group("value")

    if set(parsed) != _GMAIL_READONLY_CANARY_REQUIRED_FIELDS:
        return None, "gmail_readonly_canary_required_input_missing"
    if parsed["Mode"] != RUNTIME_MAINTENANCE_MODE:
        return None, "gmail_readonly_canary_mode_mismatch"
    if parsed["Maintenance Task ID"] != MAIL_GMAIL_READONLY_CANARY_TASK_ID:
        return None, "gmail_readonly_canary_task_id_mismatch"
    if parsed["Repository"] != REPO:
        return None, "gmail_readonly_canary_repository_mismatch"
    if _HEAD_SHA_RE.fullmatch(parsed["Expected Main SHA"]) is None:
        return None, "gmail_readonly_canary_expected_main_sha_invalid"
    return parsed, None


def _gmail_readonly_canary_receipt_report(
    receipt: Mapping[str, object],
    *,
    preflight_passed: bool,
) -> str:
    task_id = MAIL_GMAIL_READONLY_CANARY_TASK_ID
    allowed_aliases = frozenset(allowed_gmail_canary_accounts())
    blocked_reasons = frozenset(
        (
            "GMAIL_OAUTH_REVOKED",
            "GMAIL_OAUTH_SCOPE_INVALID",
            "GMAIL_CREDENTIAL_UNAVAILABLE",
            "GMAIL_ACCOUNT_ALIAS_NOT_ALLOWED",
            "GMAIL_READONLY_BOUNDS_VIOLATION",
            "GMAIL_READONLY_PROVIDER_FAILURE",
            "GMAIL_HTTP_ERROR",
            "GMAIL_TOKEN_REFRESH_FAILED",
        )
    )

    account_alias = receipt.get("account_alias")
    credential_status = receipt.get("credential_binding_status")
    oauth_status = receipt.get("oauth_refresh_status")
    gmail_status = receipt.get("gmail_readonly_status")
    count = receipt.get("probed_message_count")
    mutation_attempted = receipt.get("mutation_attempted")
    content_exposed = receipt.get("content_exposed")
    stable_reason = receipt.get("stable_reason")
    criteria = receipt.get("success_criteria")
    success = criteria == "met"

    common_valid = (
        receipt.get("maintenance_task_id") == task_id
        and isinstance(account_alias, str)
        and account_alias in (allowed_aliases | {"UNREGISTERED"})
        and isinstance(count, int)
        and not isinstance(count, bool)
        and count in {0, 1}
        and mutation_attempted is False
        and content_exposed is False
    )
    if success:
        receipt_valid = (
            common_valid
            and account_alias in allowed_aliases
            and credential_status == "USED"
            and oauth_status == "PASS"
            and gmail_status == "PASS"
            and stable_reason == "OK"
        )
    else:
        receipt_valid = (
            common_valid
            and credential_status == "BLOCKED"
            and oauth_status == "BLOCKED"
            and gmail_status == "BLOCKED"
            and stable_reason in blocked_reasons
            and criteria == "not_met"
        )

    if not receipt_valid:
        receipt = blocked_gmail_readonly_receipt(
            account_alias="UNREGISTERED",
            reason_code="GMAIL_READONLY_PROVIDER_FAILURE",
        )
        account_alias = receipt["account_alias"]
        credential_status = receipt["credential_binding_status"]
        oauth_status = receipt["oauth_refresh_status"]
        gmail_status = receipt["gmail_readonly_status"]
        count = receipt["probed_message_count"]
        mutation_attempted = receipt["mutation_attempted"]
        content_exposed = receipt["content_exposed"]
        stable_reason = receipt["stable_reason"]
        success = False

    base_report = _maintenance_report(
        "DONE" if success else "BLOCKED",
        task_id,
        [],
        "met" if success else "not_met",
    )
    bounded_lines = [
        "preflight_status=PASS" if preflight_passed else "preflight_status=NOT_RUN",
        f"account_alias={account_alias}",
        f"credential_binding_status={credential_status}",
        f"oauth_refresh_status={oauth_status}",
        f"gmail_readonly_status={gmail_status}",
        f"probed_message_count={count}",
        "mutation_attempted=false",
        "content_exposed=false",
        f"stable_reason={stable_reason}",
    ]
    if preflight_passed:
        bounded_lines.insert(1, "expected_main_sha_match=true")
    return base_report + "\n" + "\n".join(bounded_lines)

def _gmail_readonly_canary_preflight(
    expected_main_sha: str,
) -> str | None:
    task_id = MAIL_GMAIL_READONLY_CANARY_TASK_ID
    registered_checkout, status_lines, report = _mempalace_runtime_smoke_preflight(
        task_id
    )
    if report is not None or registered_checkout is None:
        return report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=registered_skeleton_checkout_unavailable"],
            "not_met",
        )

    checkout_path = registered_checkout.checkout_path

    head_sha, failure_report = _read_skeleton_sha(
        task_id,
        checkout_path,
        "HEAD",
        status_lines,
        "gmail_readonly_read_checkout_head",
    )
    if failure_report is not None or head_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=gmail_readonly_checkout_head_unavailable"],
            "not_met",
        )

    origin_main_sha, failure_report = _read_skeleton_sha(
        task_id,
        checkout_path,
        "origin/main",
        status_lines,
        "gmail_readonly_read_origin_main",
    )
    if failure_report is not None or origin_main_sha is None:
        return failure_report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=gmail_readonly_origin_main_unavailable"],
            "not_met",
        )

    expected = expected_main_sha.lower()
    if head_sha.lower() != expected or origin_main_sha.lower() != expected:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=gmail_readonly_expected_main_sha_mismatch"],
            "not_met",
        )
    return None


def mail_gmail_readonly_canary_v1(body: str) -> str:
    task_id = MAIL_GMAIL_READONLY_CANARY_TASK_ID
    parsed, reason = _gmail_readonly_canary_input(body)
    if reason is not None or parsed is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"reason={reason or 'gmail_readonly_canary_invalid_input'}"],
            "not_met",
        )

    account_alias = parsed["Account Alias"]
    if account_alias not in allowed_gmail_canary_accounts():
        return _gmail_readonly_canary_receipt_report(
            blocked_gmail_readonly_receipt(
                account_alias=account_alias,
                reason_code="GMAIL_ACCOUNT_ALIAS_NOT_ALLOWED",
            ),
            preflight_passed=False,
        )

    preflight_report = _gmail_readonly_canary_preflight(
        parsed["Expected Main SHA"]
    )
    if preflight_report is not None:
        return preflight_report

    try:
        receipt = run_gmail_readonly_canary(
            account_alias=account_alias,
            authority_environment=os.environ,
        )
    except GmailReadonlyCanaryError as exc:
        receipt = blocked_gmail_readonly_receipt(
            account_alias=account_alias,
            reason_code=exc.reason_code,
        )

    return _gmail_readonly_canary_receipt_report(
        receipt,
        preflight_passed=True,
    )


_MAIL_GMAIL_ACTIVATION_INPUT_FIELDS = frozenset(
    (
        "Mode",
        "Maintenance Task ID",
        "Repository",
        "Expected Main SHA",
        "Account Alias",
        "Runtime Sync Approval",
    )
)
_MAIL_GMAIL_ACTIVATION_REQUIRED_FIELDS = _MAIL_GMAIL_ACTIVATION_INPUT_FIELDS
_MAIL_GMAIL_ACTIVATION_APPROVAL = (
    "EXACT_HEAD_OPERATOR_REVIEW_THEN_RUNTIME_SYNC_APPROVED"
)
_MAIL_GMAIL_SERVICE = "skeleton-mail-operations.service"
_MAIL_GMAIL_TIMER = "skeleton-mail-operations.timer"


def _mail_gmail_activation_input(
    body: str,
) -> tuple[dict[str, str] | None, str | None]:
    parsed, reason = _gmail_readonly_canary_input(
        "\n".join(
            line
            for line in (body or "").splitlines()
            if not line.strip().startswith("Runtime Sync Approval:")
            and not line.strip().startswith("Maintenance Task ID:")
        )
        + f"\nMaintenance Task ID: {MAIL_GMAIL_READONLY_CANARY_TASK_ID}"
    )
    if reason is not None:
        return None, reason.replace("gmail_readonly_canary", "mail_gmail_activation")

    metadata = (body or "").strip()
    parsed_activation: dict[str, str] = {}
    for raw_line in metadata.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(
            r"(?P<field>[A-Za-z][A-Za-z0-9 ]*):\s*(?P<value>\S(?:.*\S)?)",
            line,
        )
        if match is None:
            return None, "mail_gmail_activation_noncanonical_input"
        field = match.group("field")
        if field not in _MAIL_GMAIL_ACTIVATION_INPUT_FIELDS:
            return None, "mail_gmail_activation_unknown_input_field"
        if field in parsed_activation:
            return None, "mail_gmail_activation_duplicate_input_field"
        parsed_activation[field] = match.group("value")
    if set(parsed_activation) != _MAIL_GMAIL_ACTIVATION_REQUIRED_FIELDS:
        return None, "mail_gmail_activation_required_input_missing"
    if parsed_activation["Maintenance Task ID"] != MAIL_GMAIL_PRIMARY_REGISTERED_ACTIVATION:
        return None, "mail_gmail_activation_task_id_mismatch"
    if parsed_activation["Account Alias"] != "acct:gmail-primary":
        return None, "mail_gmail_activation_account_alias_mismatch"
    if parsed_activation["Runtime Sync Approval"] != _MAIL_GMAIL_ACTIVATION_APPROVAL:
        return None, "mail_gmail_activation_runtime_sync_approval_missing"
    return parsed_activation, None


def mail_gmail_primary_registered_activation_v1(body: str) -> str:
    task_id = MAIL_GMAIL_PRIMARY_REGISTERED_ACTIVATION
    parsed, reason = _mail_gmail_activation_input(body)
    if reason is not None or parsed is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"reason={reason or 'mail_gmail_activation_invalid_input'}"],
            "not_met",
        )

    preflight_report = _gmail_readonly_canary_preflight(parsed["Expected Main SHA"])
    if preflight_report is not None:
        return preflight_report.replace(
            f"maintenance_task_id={MAIL_GMAIL_READONLY_CANARY_TASK_ID}",
            f"maintenance_task_id={task_id}",
        )

    status_lines = [
        "step=exact_main_preflight status=done",
        "account_alias=acct:gmail-primary",
    ]
    try:
        registered_bitwarden_reference_from_systemd_index(
            os.environ,
            service_id="mail-gmail",
            alias="acct:gmail-primary",
            bootstrap_required=True,
        )
    except SecretReferenceRegistrationError as exc:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, f"step=reference_bind status=failed reason={str(exc)}"],
            "not_met",
        )
    status_lines.append("step=reference_bind status=done")

    try:
        receipt = run_gmail_readonly_canary(
            account_alias="acct:gmail-primary",
            authority_environment=os.environ,
        )
    except GmailReadonlyCanaryError as exc:
        receipt = blocked_gmail_readonly_receipt(
            account_alias="acct:gmail-primary",
            reason_code=exc.reason_code,
        )
    canary_report = _gmail_readonly_canary_receipt_report(
        receipt,
        preflight_passed=True,
    )
    if not maintenance_report_is_done(canary_report):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                "step=gmail_readonly_canary status=failed",
                f"stable_reason={receipt.get('stable_reason', 'GMAIL_READONLY_PROVIDER_FAILURE')}",
            ],
            "not_met",
        )
    status_lines.append("step=gmail_readonly_canary status=done")

    for step, command in (
        ("systemd_daemon_reload", _non_interactive_sudo("systemctl", "daemon-reload")),
        ("enable_mail_timer", _non_interactive_sudo("systemctl", "enable", _MAIL_GMAIL_TIMER)),
        ("start_mail_timer", _non_interactive_sudo("systemctl", "start", _MAIL_GMAIL_TIMER)),
        ("start_mail_worker_once", _non_interactive_sudo("systemctl", "start", _MAIL_GMAIL_SERVICE)),
        (
            "verify_mail_timer_active",
            _non_interactive_sudo("systemctl", "is-active", "--quiet", _MAIL_GMAIL_TIMER),
        ),
    ):
        report = _run_maintenance_command(task_id, step, command, status_lines)
        if report is not None:
            return report

    report = _verify_maintenance_command_output(
        task_id,
        "verify_mail_worker_result",
        _non_interactive_sudo(
            "systemctl",
            "show",
            "--property=Result",
            "--value",
            _MAIL_GMAIL_SERVICE,
        ),
        "success",
        status_lines,
    )
    if report is not None:
        return report
    return _maintenance_report("DONE", task_id, status_lines, "met")


_SKELETON_CONTROL_MCP_HETZNER_INPUT_FIELDS = frozenset(
    (
        "Mode",
        "Maintenance Task ID",
        "Repository",
        "Expected Main SHA",
        "Target",
        "Operator Approval",
    )
)


def _skeleton_control_mcp_hetzner_dispatch_identity(
    expected_main_sha: str,
) -> tuple[str, str]:
    exact_main_sha = expected_main_sha.lower()
    nonce = f"{time.time_ns() & ((1 << 64) - 1):016x}"
    seed = (
        f"{SKELETON_CONTROL_MCP_HETZNER_ACTIVATE_V1}:"
        f"{REPO}:{exact_main_sha}:{nonce}"
    )
    digest = hashlib.sha256(seed.encode("ascii")).hexdigest()
    token_prefix = "skeleton-control-mcp-hetzner-activate"
    sha_ref = exact_main_sha[:12]
    return (
        f"{token_prefix}:{sha_ref}:{nonce}:{digest[:24]}",
        f"{token_prefix}:{sha_ref}:{nonce}:{digest[24:48]}",
    )


def _skeleton_control_mcp_hetzner_input(
    body: str,
) -> tuple[dict[str, str] | None, str | None]:
    from core.runner_controller_privileged_gateway import (
        SKELETON_CONTROL_MCP_HETZNER_OPERATOR_APPROVAL,
    )

    parsed: dict[str, str] = {}
    metadata = (body or "").strip()
    if not metadata:
        return None, "skeleton_control_mcp_required_input_missing"
    for raw_line in metadata.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(
            r"(?P<field>[A-Za-z][A-Za-z0-9 ]*):\s*(?P<value>\S(?:.*\S)?)",
            line,
        )
        if match is None:
            return None, "skeleton_control_mcp_noncanonical_input"
        field = match.group("field")
        if field not in _SKELETON_CONTROL_MCP_HETZNER_INPUT_FIELDS:
            return None, "skeleton_control_mcp_unknown_input_field"
        if field in parsed:
            return None, "skeleton_control_mcp_duplicate_input_field"
        parsed[field] = match.group("value")
    if set(parsed) != _SKELETON_CONTROL_MCP_HETZNER_INPUT_FIELDS:
        return None, "skeleton_control_mcp_required_input_missing"
    if parsed["Mode"] != RUNTIME_MAINTENANCE_MODE:
        return None, "skeleton_control_mcp_mode_mismatch"
    if parsed["Maintenance Task ID"] != SKELETON_CONTROL_MCP_HETZNER_ACTIVATE_V1:
        return None, "skeleton_control_mcp_task_id_mismatch"
    if parsed["Repository"] != REPO:
        return None, "skeleton_control_mcp_repository_mismatch"
    if re.fullmatch(r"[0-9a-f]{40}", parsed["Expected Main SHA"]) is None:
        return None, "skeleton_control_mcp_expected_main_sha_invalid"
    if parsed["Target"] != "runner-controller":
        return None, "skeleton_control_mcp_target_mismatch"
    if parsed["Operator Approval"] != SKELETON_CONTROL_MCP_HETZNER_OPERATOR_APPROVAL:
        return None, "skeleton_control_mcp_operator_approval_mismatch"
    return parsed, None


def _skeleton_control_mcp_hetzner_checkout_proof(
    task_id: str,
) -> tuple[
    RegisteredProjectCheckout | None,
    list[str],
    str | None,
    str | None,
    str | None,
]:
    from core.runner_controller_privileged_gateway import CANONICAL_CHECKOUT_PATH

    registered, report = _registered_skeleton_checkout(task_id)
    if report is not None or registered is None:
        return None, [], None, None, report
    checkout = registered.checkout_path
    status_lines = list(registered.status_lines)
    if checkout != CANONICAL_CHECKOUT_PATH:
        return None, status_lines, None, None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_path_not_canonical"],
            "not_met",
        )
    present = _verify_skeleton_checkout_present(task_id, registered)
    if present is not None:
        return None, status_lines, None, None, present
    origin = _read_skeleton_origin(task_id, registered, status_lines)
    if origin is not None:
        return None, status_lines, None, None, origin
    branch = _read_skeleton_current_branch(task_id, checkout, status_lines)
    if branch is not None:
        return None, status_lines, None, None, branch
    clean = _read_skeleton_clean_state(task_id, checkout, status_lines)
    if clean is not None:
        return None, status_lines, None, None, clean
    fetched = _fetch_skeleton_origin_main(task_id, checkout, status_lines)
    if fetched is not None:
        return None, status_lines, None, None, fetched

    head_sha, failure = _read_skeleton_sha(
        task_id, checkout, "HEAD", status_lines, "read_checkout_head"
    )
    if failure is not None or head_sha is None:
        return None, status_lines, None, None, failure or _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=checkout_head_read_failed"],
            "not_met",
        )
    origin_main_sha, failure = _read_skeleton_sha(
        task_id, checkout, "origin/main", status_lines, "read_origin_main"
    )
    if failure is not None or origin_main_sha is None:
        return None, status_lines, None, None, failure or _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=origin_main_read_failed"],
            "not_met",
        )
    output, failure = _run_freshness_command(
        ["git", "-C", str(checkout), "ls-remote", "origin", "refs/heads/main"],
        status_lines,
        "read_github_main",
    )
    parts = (output or "").split()
    github_sha = parts[0].lower() if parts else ""
    if (
        failure is not None
        or _HEAD_SHA_RE.fullmatch(github_sha) is None
        or len(parts) < 2
        or parts[1] != "refs/heads/main"
    ):
        return None, status_lines, None, None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, failure or "reason=github_main_read_failed"],
            "not_met",
        )
    if len({head_sha, origin_main_sha, github_sha}) != 1:
        return None, status_lines, None, None, _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=registered_checkout_not_exact_main"],
            "not_met",
        )
    return registered, status_lines, head_sha, github_sha, None


def _skeleton_control_mcp_hetzner_receipt_valid(
    receipt: Mapping[str, object],
    *,
    expected_main_sha: str,
) -> bool:
    from core.runner_controller_privileged_gateway import (
        RECEIPT_SCHEMA_ID,
        SKELETON_CONTROL_MCP_HETZNER_SOURCE_BLOB,
        SKELETON_CONTROL_MCP_HETZNER_SOURCE_SHA256,
    )

    status = receipt.get("status")
    if (
        receipt.get("schema") != RECEIPT_SCHEMA_ID
        or status not in {"DONE", "NEEDS_OPERATOR"}
    ):
        return False
    reason = receipt.get("reason")
    if not isinstance(reason, str) or re.fullmatch(r"[A-Z0-9_]{1,80}", reason) is None:
        return False
    if (
        receipt.get("action_id") != SKELETON_CONTROL_MCP_HETZNER_ACTIVATE_V1
        or receipt.get("repository") != REPO
        or receipt.get("target") != "runner-controller"
    ):
        return False
    for key in (
        "private_evidence_exposed",
        "stderr_exposed",
        "env_exposed",
        "private_paths_exposed",
    ):
        if receipt.get(key) is not False:
            return False
    if any(
        key in receipt
        for key in (
            "payload",
            "raw_payload",
            "stderr",
            "env",
            "environment",
            "path",
            "paths",
            "private_key",
            "private_keys",
            "private_path",
            "private_paths",
            "ssh_private_key",
            "checkout_path",
        )
    ):
        return False
    installer_sha256 = receipt.get("installer_sha256")
    if (
        installer_sha256 is not None
        and installer_sha256 != SKELETON_CONTROL_MCP_HETZNER_SOURCE_SHA256
    ):
        return False
    if status == "NEEDS_OPERATOR":
        mutation_flags = (
            receipt.get("mutation_started"),
            receipt.get("mutation_performed"),
            receipt.get("external_side_effects_executed"),
        )
        pre_dispatch_failure = mutation_flags == (False, False, False)
        post_dispatch_failure = mutation_flags == (True, True, True)
        if not pre_dispatch_failure and not post_dispatch_failure:
            return False
        if reason == "SKELETON_CONTROL_MCP_HETZNER_LAUNCHER_VERIFIED":
            return False
        if (
            "activation_executed" in receipt
            and receipt.get("activation_executed") is not False
        ):
            return False
        if (
            "installed_artifacts_verified" in receipt
            and receipt.get("installed_artifacts_verified") is not False
        ):
            return False
        if post_dispatch_failure and (
            receipt.get("expected_main_sha") != expected_main_sha
            or receipt.get("source_blob") != SKELETON_CONTROL_MCP_HETZNER_SOURCE_BLOB
        ):
            return False
        if "protected_copy_verified" in receipt:
            protected_copy_verified = receipt.get("protected_copy_verified")
            if protected_copy_verified not in {True, False}:
                return False
            if pre_dispatch_failure and protected_copy_verified is True:
                return False
        return True
    if (
        reason != "SKELETON_CONTROL_MCP_HETZNER_LAUNCHER_VERIFIED"
        or receipt.get("expected_main_sha") != expected_main_sha
        or receipt.get("source_blob") != SKELETON_CONTROL_MCP_HETZNER_SOURCE_BLOB
        or installer_sha256 != SKELETON_CONTROL_MCP_HETZNER_SOURCE_SHA256
        or receipt.get("mutation_started") is not True
        or receipt.get("mutation_performed") is not True
        or receipt.get("external_side_effects_executed") is not True
        or receipt.get("protected_copy_verified") is not True
        or receipt.get("installed_artifacts_verified") is not True
        or receipt.get("activation_executed") is not False
    ):
        return False
    return True


def skeleton_control_mcp_hetzner_activate_v1(body: str) -> str:
    task_id = SKELETON_CONTROL_MCP_HETZNER_ACTIVATE_V1
    parsed, reason = _skeleton_control_mcp_hetzner_input(body)
    if reason is not None or parsed is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"reason={reason or 'skeleton_control_mcp_invalid_input'}"],
            "not_met",
        )

    registered, status_lines, head_sha, github_sha, report = (
        _skeleton_control_mcp_hetzner_checkout_proof(task_id)
    )
    if report is not None or registered is None or head_sha is None or github_sha is None:
        return report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=registered_skeleton_checkout_unavailable"],
            "not_met",
        )
    expected_main_sha = parsed["Expected Main SHA"].lower()
    if head_sha != expected_main_sha or github_sha != expected_main_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"github_main_sha={github_sha}",
                "reason=expected_head_sha_mismatch",
            ],
            "not_met",
        )

    from core.runner_controller_privileged_gateway import (
        LocalSudoGatewayTransport,
        SKELETON_CONTROL_MCP_HETZNER_OPERATOR_APPROVAL,
        build_gateway_request,
    )

    request_id, idempotency_key = _skeleton_control_mcp_hetzner_dispatch_identity(
        expected_main_sha
    )
    request = build_gateway_request(
        request_id=request_id,
        idempotency_key=idempotency_key,
        expected_main_sha=expected_main_sha,
        registered_clean_main_sha=head_sha,
        github_main_sha=github_sha,
        checkout_path=registered.checkout_path,
        checkout_head_sha=head_sha,
        checkout_origin_main_sha=head_sha,
    )
    request["action_id"] = SKELETON_CONTROL_MCP_HETZNER_ACTIVATE_V1
    request["operator_approval"] = SKELETON_CONTROL_MCP_HETZNER_OPERATOR_APPROVAL
    code, payload = LocalSudoGatewayTransport().submit(request)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=privileged_gateway_transport_failed"],
            "not_met",
        )
    try:
        receipt = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=privileged_gateway_receipt_invalid"],
            "not_met",
        )
    if not isinstance(receipt, Mapping) or not _skeleton_control_mcp_hetzner_receipt_valid(
        receipt,
        expected_main_sha=expected_main_sha,
    ):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=privileged_gateway_receipt_invalid"],
            "not_met",
        )

    gateway_status = str(receipt["status"])
    public_lines = [
        *status_lines,
        f"expected_main_sha={receipt.get('expected_main_sha', expected_main_sha)}",
        f"github_main_sha={github_sha}",
        f"gateway_status={gateway_status}",
        f"protected_copy_verified={str(receipt.get('protected_copy_verified') is True).lower()}",
        f"installed_artifacts_verified={str(receipt.get('installed_artifacts_verified') is True).lower()}",
        f"mutation_started={str(receipt.get('mutation_started') is True).lower()}",
        f"mutation_performed={str(receipt.get('mutation_performed') is True).lower()}",
        f"activation_executed={str(receipt.get('activation_executed') is True).lower()}",
        f"external_side_effects_executed={str(receipt.get('external_side_effects_executed') is True).lower()}",
        f"private_evidence_exposed={str(receipt.get('private_evidence_exposed') is True).lower()}",
        f"reason={receipt['reason']}",
        "action=typed_gateway_dispatch",
        "generic_check_project_checkout=false",
    ]
    if isinstance(receipt.get("source_blob"), str):
        public_lines.insert(4, f"source_blob={receipt['source_blob']}")
    if isinstance(receipt.get("installer_sha256"), str):
        public_lines.insert(5, f"installer_sha256={receipt['installer_sha256']}")
    success = gateway_status == "DONE" and receipt.get("installed_artifacts_verified") is True
    return _maintenance_report(
        "DONE" if success else "NEEDS_OPERATOR",
        task_id,
        public_lines,
        "met" if success else "not_met",
    )


_RUNNER_CONTROLLER_REFRESH_PRE_EXECUTOR_REASONS = frozenset(
    (
        "ACTION_NOT_REGISTERED",
        "ACTION_REGISTRY_DRIFT",
        "CAPABILITY_REGISTRY_GATEWAY_MISSING",
        "CAPABILITY_REGISTRY_GATEWAY_UNAPPROVED",
        "CHECKOUT_CONFIG_UNAPPROVED",
        "REQUEST_SHA_MISMATCH",
    )
)


def _runner_controller_refresh_input(
    body: str,
) -> tuple[dict[str, str] | None, str | None]:
    from core.runner_controller_privileged_gateway import (
        RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_OPERATOR_APPROVAL,
        RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_TASK_ID,
    )

    metadata = (body or "").strip()
    parsed_refresh: dict[str, str] = {}
    if not metadata:
        return None, "runner_controller_refresh_required_input_missing"
    for raw_line in metadata.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(
            r"(?P<field>[A-Za-z][A-Za-z0-9 ]*):\s*(?P<value>\S(?:.*\S)?)",
            line,
        )
        if match is None:
            return None, "runner_controller_refresh_noncanonical_input"
        field = match.group("field")
        if field not in _SKELETON_CONTROL_MCP_HETZNER_INPUT_FIELDS:
            return None, "runner_controller_refresh_unknown_input_field"
        if field in parsed_refresh:
            return None, "runner_controller_refresh_duplicate_input_field"
        parsed_refresh[field] = match.group("value")
    if set(parsed_refresh) != _SKELETON_CONTROL_MCP_HETZNER_INPUT_FIELDS:
        return None, "runner_controller_refresh_required_input_missing"
    if parsed_refresh["Mode"] != RUNTIME_MAINTENANCE_MODE:
        return None, "runner_controller_refresh_mode_mismatch"
    if parsed_refresh["Maintenance Task ID"] != RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_TASK_ID:
        return None, "runner_controller_refresh_task_id_mismatch"
    if parsed_refresh["Repository"] != REPO:
        return None, "runner_controller_refresh_repository_mismatch"
    if re.fullmatch(r"[0-9a-f]{40}", parsed_refresh["Expected Main SHA"]) is None:
        return None, "runner_controller_refresh_expected_main_sha_invalid"
    if parsed_refresh["Target"] != "runner-controller":
        return None, "runner_controller_refresh_target_mismatch"
    if (
        parsed_refresh["Operator Approval"]
        != RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_OPERATOR_APPROVAL
    ):
        return None, "runner_controller_refresh_operator_approval_mismatch"
    return parsed_refresh, None


def _runner_controller_refresh_receipt_valid(
    receipt: Mapping[str, object],
    *,
    expected_main_sha: str,
) -> bool:
    from core.runner_controller_privileged_gateway import (
        RECEIPT_SCHEMA_ID,
        RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_TASK_ID,
    )

    status = receipt.get("status")
    reason = receipt.get("reason")
    if (
        receipt.get("schema") != RECEIPT_SCHEMA_ID
        or status not in {"DONE", "NEEDS_OPERATOR"}
        or not isinstance(reason, str)
        or re.fullmatch(r"[A-Z0-9_]{1,80}", reason) is None
        or receipt.get("action_id")
        != RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_TASK_ID
        or receipt.get("repository") != REPO
        or receipt.get("target") != "runner-controller"
        or receipt.get("expected_main_sha") != expected_main_sha
        or receipt.get("activation_executed") is not False
        or receipt.get("action_present") is not True
    ):
        return False
    if receipt.get("registry_refresh") not in {"DONE", "NEEDS_OPERATOR"}:
        return False
    for key in (
        "mutation_started",
        "mutation_performed",
        "external_side_effects_executed",
        "private_evidence_exposed",
        "stderr_exposed",
        "env_exposed",
        "private_paths_exposed",
    ):
        if key not in receipt or not isinstance(receipt.get(key), bool):
            return False
    for key in (
        "private_evidence_exposed",
        "stderr_exposed",
        "env_exposed",
        "private_paths_exposed",
    ):
        if receipt.get(key) is not False:
            return False
    if any(
        key in receipt
        for key in (
            "payload",
            "raw_payload",
            "stderr",
            "stdout",
            "env",
            "environment",
            "path",
            "paths",
            "argv",
            "command",
            "checkout_path",
            "private_path",
            "private_paths",
        )
    ):
        return False
    if status == "DONE":
        return (
            receipt.get("registry_refresh") == "DONE"
            and receipt.get("mutation_performed") is True
            and receipt.get("external_side_effects_executed") is True
        )
    return (
        receipt.get("registry_refresh") == "NEEDS_OPERATOR"
        and receipt.get("mutation_performed") is False
        and receipt.get("external_side_effects_executed") is False
        and reason in _RUNNER_CONTROLLER_REFRESH_PRE_EXECUTOR_REASONS
    )


def _runner_controller_refresh_gateway_identity(expected_main_sha: str) -> tuple[str, str]:
    if re.fullmatch(r"[0-9a-f]{40}", expected_main_sha) is None:
        raise ValueError("runner_controller_refresh_expected_main_sha_invalid")
    return (
        f"runner-controller-refresh-trust-anchor-bundle-v1-request-{expected_main_sha}",
        f"runner-controller-refresh-trust-anchor-bundle-v1-idempotency-{expected_main_sha}",
    )


def runner_controller_refresh_trust_anchor_bundle_v1(body: str) -> str:
    task_id = RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_V1
    parsed, reason = _runner_controller_refresh_input(body)
    if reason is not None or parsed is None:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [f"reason={reason or 'runner_controller_refresh_invalid_input'}"],
            "not_met",
        )

    registered, status_lines, head_sha, github_sha, report = (
        _skeleton_control_mcp_hetzner_checkout_proof(task_id)
    )
    if report is not None or registered is None or head_sha is None or github_sha is None:
        return report or _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=registered_skeleton_checkout_unavailable"],
            "not_met",
        )
    expected_main_sha = parsed["Expected Main SHA"].lower()
    if head_sha != expected_main_sha or github_sha != expected_main_sha:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [
                *status_lines,
                f"github_main_sha={github_sha}",
                "reason=expected_head_sha_mismatch",
            ],
            "not_met",
        )

    from core.runner_controller_privileged_gateway import (
        LocalSudoGatewayTransport,
        RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_OPERATOR_APPROVAL,
        RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_TASK_ID,
        build_gateway_request,
    )

    request_id, idempotency_key = _runner_controller_refresh_gateway_identity(
        expected_main_sha
    )
    request = build_gateway_request(
        request_id=request_id,
        idempotency_key=idempotency_key,
        expected_main_sha=expected_main_sha,
        registered_clean_main_sha=head_sha,
        github_main_sha=github_sha,
        checkout_path=registered.checkout_path,
        checkout_head_sha=head_sha,
        checkout_origin_main_sha=head_sha,
    )
    request["action_id"] = RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_TASK_ID
    request["operator_approval"] = (
        RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_OPERATOR_APPROVAL
    )
    code, payload = LocalSudoGatewayTransport().submit(request)
    if code != 0:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=privileged_gateway_transport_failed"],
            "not_met",
        )
    try:
        receipt = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=privileged_gateway_receipt_invalid"],
            "not_met",
        )
    if not isinstance(receipt, Mapping) or not _runner_controller_refresh_receipt_valid(
        receipt,
        expected_main_sha=expected_main_sha,
    ):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            [*status_lines, "reason=privileged_gateway_receipt_invalid"],
            "not_met",
        )

    gateway_status = str(receipt["status"])
    public_lines = [
        *status_lines,
        f"expected_main_sha={receipt.get('expected_main_sha')}",
        f"github_main_sha={github_sha}",
        f"gateway_status={gateway_status}",
        f"registry_refresh={receipt.get('registry_refresh')}",
        f"action_present={str(receipt.get('action_present') is True).lower()}",
        f"mutation_performed={str(receipt.get('mutation_performed') is True).lower()}",
        f"external_side_effects_executed={str(receipt.get('external_side_effects_executed') is True).lower()}",
        f"activation_executed={str(receipt.get('activation_executed') is True).lower()}",
        f"private_evidence_exposed={str(receipt.get('private_evidence_exposed') is True).lower()}",
        f"reason={receipt['reason']}",
        "action=typed_gateway_dispatch",
        "generic_check_project_checkout=false",
    ]
    success = gateway_status == "DONE" and receipt.get("registry_refresh") == "DONE"
    return _maintenance_report(
        "DONE" if success else "NEEDS_OPERATOR",
        task_id,
        public_lines,
        "met" if success else "not_met",
    )


def runner_controller_repair_codex_state_mount_v1(body: str) -> str:
    task_id = "runner_controller_repair_codex_state_mount_v1"
    registered, report = _registered_skeleton_checkout(task_id)
    if report is not None:
        return report
    assert registered is not None
    checkout = registered.checkout_path
    status_lines = list(registered.status_lines)
    present = _verify_skeleton_checkout_present(task_id, registered)
    if present is not None:
        return present
    origin = _read_skeleton_origin(task_id, registered, status_lines)
    if origin is not None:
        return origin
    branch = _read_skeleton_current_branch(task_id, checkout, status_lines)
    if branch is not None:
        return branch
    clean = _read_skeleton_clean_state(task_id, checkout, status_lines)
    if clean is not None:
        return clean
    fetched = _fetch_skeleton_origin_main(task_id, checkout, status_lines)
    if fetched is not None:
        return fetched
    values=[]
    for ref,step in (("HEAD","read_checkout_head"),("origin/main","read_origin_main")):
        sha, failure = _read_skeleton_sha(task_id, checkout, ref, status_lines, step)
        if failure is not None or sha is None:
            return failure or _maintenance_report("BLOCKED",task_id,[*status_lines,f"reason={step}_failed"],"not_met")
        values.append(sha)
    out, failure = _run_freshness_command(["git","-C",str(checkout),"ls-remote","origin","refs/heads/main"],status_lines,"read_github_main")
    parts=(out or "").split(); github_sha=parts[0].lower() if parts else ""
    if failure is not None or _HEAD_SHA_RE.fullmatch(github_sha) is None or len(parts)<2 or parts[1]!="refs/heads/main":
        return _maintenance_report("BLOCKED",task_id,[*status_lines,failure or "reason=github_main_read_failed"],"not_met")
    if len({values[0],values[1],github_sha}) != 1:
        return _maintenance_report("BLOCKED",task_id,[*status_lines,"reason=registered_checkout_not_exact_main"],"not_met")
    from core.runner_controller_privileged_gateway import LocalSudoGatewayTransport,RUNNER_CONTROLLER_REPAIR_CODEX_STATE_MOUNT_OPERATOR_APPROVAL,RUNNER_CONTROLLER_REPAIR_CODEX_STATE_MOUNT_TASK_ID,build_gateway_request
    request=build_gateway_request(request_id="repair-codex-state-mount-3584",idempotency_key="runner-controller-codex-state-mount-repair-20260828-v1",expected_main_sha=values[0],registered_clean_main_sha=values[0],github_main_sha=github_sha,checkout_path=checkout,checkout_head_sha=values[0],checkout_origin_main_sha=values[1])
    request["action_id"]=RUNNER_CONTROLLER_REPAIR_CODEX_STATE_MOUNT_TASK_ID
    request["operator_approval"]=RUNNER_CONTROLLER_REPAIR_CODEX_STATE_MOUNT_OPERATOR_APPROVAL
    code,payload=LocalSudoGatewayTransport().submit(request)
    if code != 0:
        return _maintenance_report("BLOCKED",task_id,[*status_lines,"reason=privileged_gateway_transport_failed"],"not_met")
    try: receipt=json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError,json.JSONDecodeError):
        return _maintenance_report("BLOCKED",task_id,[*status_lines,"reason=privileged_gateway_receipt_invalid"],"not_met")
    if not isinstance(receipt,dict):
        return _maintenance_report("BLOCKED",task_id,[*status_lines,"reason=privileged_gateway_receipt_invalid"],"not_met")
    gateway_status=str(receipt.get("status") or "NEEDS_OPERATOR").upper(); gateway_reason=str(receipt.get("reason") or "GATEWAY_RESULT_MISSING")
    status_lines += [f"gateway_status={gateway_status}",f"reason={gateway_reason}","action=typed_gateway_dispatch","generic_check_project_checkout=false"]
    return _maintenance_report("DONE" if gateway_status=="DONE" else "NEEDS_OPERATOR",task_id,status_lines,"met" if gateway_status=="DONE" else "not_met")

def _runner_vnext_preflight_safe_root() -> Path:
    raw = os.environ.get(RUNNER_VNEXT_STATE_ROOT_ENV, "").strip()
    if not raw or raw == ":memory:":
        raise RuntimeError("preflight_state_root_invalid")
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise RuntimeError("preflight_state_root_invalid")
    try:
        info = candidate.lstat()
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise RuntimeError("preflight_state_root_invalid") from exc
    if (
        stat.S_ISLNK(info.st_mode)
        or not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) & 0o077
    ):
        raise RuntimeError("preflight_state_root_invalid")
    return resolved


def _runner_vnext_preflight_safe_file(raw: str, root: Path, reason: str) -> Path:
    if not raw or raw == ":memory:":
        raise RuntimeError(reason)
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise RuntimeError(reason)
    lexical = Path(os.path.abspath(str(candidate)))
    try:
        relative = lexical.relative_to(root)
    except ValueError as exc:
        raise RuntimeError(reason) from exc
    cursor = root
    for part in relative.parts[:-1]:
        cursor = cursor / part
        try:
            info = cursor.lstat()
        except OSError as exc:
            raise RuntimeError(reason) from exc
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise RuntimeError(reason)
    try:
        info = lexical.lstat()
        resolved = lexical.resolve(strict=True)
    except OSError as exc:
        raise RuntimeError(reason) from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise RuntimeError(reason)
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise RuntimeError(reason)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise RuntimeError(reason) from exc
    return resolved


def _runner_vnext_readonly_db(path: Path, kind: str, now: float) -> dict[str, int | bool]:
    uri = "file:" + urllib.parse.quote(str(path), safe="/") + "?mode=ro"
    expected = (
        {"runner_vnext_operation_events", "runner_vnext_operation_starts"}
        if kind == "ledger"
        else {"runner_vnext_lane_fences", "runner_vnext_lane_leases"}
    )
    try:
        connection = sqlite3.connect(uri, uri=True, timeout=2.0)
    except (OSError, sqlite3.Error) as exc:
        raise RuntimeError("preflight_sqlite_open_failed") from exc
    try:
        connection.execute("PRAGMA query_only = ON")
        query_only = connection.execute("PRAGMA query_only").fetchone()
        if not query_only or int(query_only[0]) != 1:
            raise RuntimeError("preflight_sqlite_not_read_only")
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        if not integrity or str(integrity[0]).lower() != "ok":
            raise RuntimeError("preflight_sqlite_integrity_failed")
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('runner_vnext_operation_events','runner_vnext_operation_starts',"
            "'runner_vnext_lane_fences','runner_vnext_lane_leases')"
        ).fetchall()
        if {str(row[0]) for row in rows} != expected:
            raise RuntimeError("preflight_sqlite_schema_missing")
        connection.execute("SELECT 1").fetchone()
        if kind == "ledger":
            unresolved = connection.execute(
                "SELECT COUNT(*) FROM runner_vnext_operation_starts AS s "
                "WHERE NOT EXISTS (SELECT 1 FROM runner_vnext_operation_events AS e "
                "WHERE e.idempotency_key=s.idempotency_key AND e.terminal=1)"
            ).fetchone()
            events = connection.execute(
                "SELECT COUNT(*) FROM runner_vnext_operation_events"
            ).fetchone()
            return {
                "read_only": True,
                "reopen_ready": True,
                "unresolved_started_count": int(unresolved[0]) if unresolved else 0,
                "ledger_event_count": int(events[0]) if events else 0,
            }
        leases = connection.execute(
            "SELECT COUNT(*) FROM runner_vnext_lane_leases "
            "WHERE heartbeat_at + ttl_seconds > ?",
            (now,),
        ).fetchone()
        stale = connection.execute(
            "SELECT COUNT(*) FROM runner_vnext_lane_leases "
            "WHERE heartbeat_at + ttl_seconds <= ?",
            (now,),
        ).fetchone()
        fences = connection.execute(
            "SELECT COUNT(*) FROM runner_vnext_lane_fences"
        ).fetchone()
        return {
            "read_only": True,
            "reopen_ready": True,
            "active_lease_count": int(leases[0]) if leases else 0,
            "stale_lease_count": int(stale[0]) if stale else 0,
            "fence_count": int(fences[0]) if fences else 0,
        }
    except (OSError, sqlite3.Error) as exc:
        raise RuntimeError("preflight_sqlite_query_failed") from exc
    finally:
        connection.close()


def _runner_vnext_readonly_db_reconciled(
    path: Path, kind: str, now: float
) -> dict[str, int | bool]:
    first = _runner_vnext_readonly_db(path, kind, now)
    second = _runner_vnext_readonly_db(path, kind, now)
    if first != second:
        raise RuntimeError("preflight_sqlite_reopen_mismatch")
    return first


def _runner_vnext_preflight_systemctl(unit: str, operation: str) -> str:
    code, output = run_command(
        ["systemctl", operation, unit],
        timeout=10,
    )
    value = output.strip().splitlines()[0].strip().lower() if output.strip() else ""
    allowed = {
        "active",
        "inactive",
        "failed",
        "unknown",
        "not-found",
        "activating",
        "enabled",
        "disabled",
        "static",
        "masked",
        "indirect",
        "generated",
    }
    if value not in allowed:
        raise RuntimeError("preflight_systemctl_state_invalid")
    if code != 0 and value not in {
        "inactive",
        "failed",
        "disabled",
        "unknown",
        "not-found",
        "masked",
        "activating",
    }:
        raise RuntimeError("preflight_systemctl_probe_failed")
    return value


def _runner_vnext_preflight_systemd_load_state(unit: str) -> str:
    code, output = run_command(
        ["systemctl", "show", unit, "--property=LoadState", "--value"],
        timeout=10,
    )
    states = [line.strip().lower() for line in output.splitlines() if line.strip()]
    if len(states) != 1:
        raise RuntimeError("preflight_systemd_load_state_invalid")
    value = states[0]
    allowed = {"loaded", "not-found", "masked", "error", "bad-setting"}
    if value not in allowed:
        raise RuntimeError("preflight_systemd_load_state_invalid")
    if code != 0 and value not in {"not-found", "masked", "error", "bad-setting"}:
        raise RuntimeError("preflight_systemd_load_probe_failed")
    return value


def _runner_vnext_preflight_attestation(
    root: Path, now: float
) -> tuple[str, bool]:
    path = root / RUNNER_VNEXT_EXTERNAL_ATTESTATION_FILENAME
    try:
        safe_path = _runner_vnext_preflight_safe_file(
            str(path), root, "preflight_attestation_file_invalid"
        )
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(safe_path, flags)
        try:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) & 0o077
            ):
                raise RuntimeError("preflight_attestation_file_invalid")
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = os.read(fd, 8192)
                if not chunk:
                    break
                total += len(chunk)
                if total > 65536:
                    raise RuntimeError("preflight_attestation_oversize")
                chunks.append(chunk)
        finally:
            os.close(fd)
        envelope = json.loads(b"".join(chunks).decode("utf-8"))
    except FileNotFoundError as exc:
        raise RuntimeError("preflight_attestation_missing") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise RuntimeError("preflight_attestation_invalid") from exc
    if not isinstance(envelope, dict):
        raise RuntimeError("preflight_attestation_invalid")
    required = {
        "schema",
        "repository",
        "target_issue",
        "profile",
        "route",
        "binding_sha256",
        "idempotency_sha256",
        "generation",
        "snapshot",
        "payload_sha256",
    }
    if set(envelope) != required:
        raise RuntimeError("preflight_attestation_schema_invalid")
    payload = {key: envelope[key] for key in envelope if key != "payload_sha256"}
    expected_digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if envelope.get("payload_sha256") != expected_digest:
        raise RuntimeError("preflight_attestation_digest_invalid")
    if (
        envelope.get("schema") != "skeleton.runner_vnext_external_attestation_envelope.v1"
        or envelope.get("repository") != REPO
        or envelope.get("profile") != RUNNER_VNEXT_EXTERNAL_ATTESTATION_PROFILE
        or envelope.get("route") != "diagnostic"
    ):
        raise RuntimeError("preflight_attestation_identity_invalid")
    snapshot = envelope.get("snapshot")
    if not isinstance(snapshot, dict):
        raise RuntimeError("preflight_attestation_snapshot_invalid")
    snapshot_keys = {
        "schema",
        "node_id",
        "generation",
        "route_rank",
        "capabilities",
        "supported_adapters",
        "supported_lanes",
        "privacy_classes",
        "resource_patterns",
        "observed_at",
        "expires_at",
        "attestation_ref",
    }
    if set(snapshot) != snapshot_keys:
        raise RuntimeError("preflight_attestation_snapshot_invalid")
    if snapshot.get("schema") != RUNNER_VNEXT_NODE_SNAPSHOT_SCHEMA:
        raise RuntimeError("preflight_attestation_snapshot_invalid")
    observed = snapshot.get("observed_at")
    expires = snapshot.get("expires_at")
    if (
        isinstance(observed, bool)
        or isinstance(expires, bool)
        or not isinstance(observed, (int, float))
        or not isinstance(expires, (int, float))
    ):
        raise RuntimeError("preflight_attestation_time_invalid")
    if observed > now:
        raise RuntimeError("preflight_attestation_time_invalid")
    if expires <= now:
        return "stale", False
    if expires <= observed or expires - observed > 45.0:
        raise RuntimeError("preflight_attestation_ttl_invalid")
    reference = snapshot.get("attestation_ref")
    if (
        not isinstance(reference, str)
        or not reference.startswith("attestation:external-boundary:")
        or any(token in reference.lower() for token in ("private", "secret", "/", "\\"))
    ):
        raise RuntimeError("preflight_attestation_reference_invalid")
    return "fresh", True


def runner_vnext_readonly_preflight(workdir: str | Path) -> str:
    task_id = RUNNER_VNEXT_READONLY_PREFLIGHT_TASK_ID
    status_lines = [
        f"preflight_schema={RUNNER_VNEXT_PREFLIGHT_SCHEMA}",
        "report_mode=read_only",
        "mutation_performed=false",
        "public_safe=true",
    ]
    blockers: list[str] = []
    checkout_sha = "missing"
    github_sha = "missing"
    try:
        code, output = run_command(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=workdir,
            timeout=15,
        )
        value = output.strip().lower()
        if code != 0 or _HEAD_SHA_RE.fullmatch(value) is None:
            raise RuntimeError("preflight_checkout_probe_failed")
        checkout_sha = value
    except (OSError, RuntimeError):
        blockers.append("checkout_probe_failed")
    try:
        code, output = run_command(
            ["gh", "api", f"repos/{REPO}/commits/main", "--jq", ".sha"],
            cwd=workdir,
            timeout=15,
        )
        value = output.strip().lower()
        if code != 0 or _HEAD_SHA_RE.fullmatch(value) is None:
            raise RuntimeError("preflight_github_probe_failed")
        github_sha = value
    except (OSError, RuntimeError):
        blockers.append("github_main_probe_failed")
    status_lines.extend(
        [
            f"checkout_head_sha={checkout_sha}",
            f"github_main_sha={github_sha}",
            f"checkout_github_equal={str(checkout_sha == github_sha and checkout_sha != 'missing').lower()}",
        ]
    )
    if checkout_sha == "missing" or github_sha == "missing" or checkout_sha != github_sha:
        blockers.append("checkout_github_mismatch")
    mode = runner_mode_decision()
    normalized_mode = mode.mode if mode.mode is not None else "invalid"
    status_lines.append(f"runner_mode={normalized_mode}")
    if mode.mode is None:
        blockers.append("runner_mode_invalid")
    service_state = "unknown"
    timer_state = "unknown"
    timer_enabled = "unknown"
    service_load_state = "unknown"
    timer_load_state = "unknown"
    try:
        service_state = _runner_vnext_preflight_systemctl(
            RUNNER_LEGACY_SERVICE_UNIT, "is-active"
        )
    except RuntimeError:
        blockers.append("legacy_service_probe_failed")
    try:
        timer_state = _runner_vnext_preflight_systemctl(
            RUNNER_LEGACY_TIMER_UNIT, "is-active"
        )
    except RuntimeError:
        blockers.append("legacy_timer_probe_failed")
    try:
        timer_enabled = _runner_vnext_preflight_systemctl(
            RUNNER_LEGACY_TIMER_UNIT, "is-enabled"
        )
    except RuntimeError:
        blockers.append("legacy_timer_enabled_probe_failed")
    try:
        service_load_state = _runner_vnext_preflight_systemd_load_state(
            RUNNER_LEGACY_SERVICE_UNIT
        )
    except RuntimeError:
        blockers.append("legacy_service_load_probe_failed")
    try:
        timer_load_state = _runner_vnext_preflight_systemd_load_state(
            RUNNER_LEGACY_TIMER_UNIT
        )
    except RuntimeError:
        blockers.append("legacy_timer_load_probe_failed")
    status_lines.extend(
        [
            f"legacy_service_state={service_state}",
            f"legacy_timer_state={timer_state}",
            f"legacy_timer_enabled_state={timer_enabled}",
            f"legacy_service_load_state={service_load_state}",
            f"legacy_timer_load_state={timer_load_state}",
        ]
    )
    if service_state not in {"active", "activating"}:
        blockers.append("legacy_service_not_active")
    if timer_state != "active":
        blockers.append("legacy_timer_not_active")
    if timer_enabled != "enabled":
        blockers.append("legacy_timer_not_enabled")
    rollback_available = (
        service_load_state == "loaded"
        and timer_load_state == "loaded"
    )
    status_lines.append(f"rollback_available={str(rollback_available).lower()}")
    if not rollback_available:
        blockers.append("legacy_rollback_unavailable")
    store_fields: dict[str, object] = {
        "ledger_file_backed": False,
        "lease_file_backed": False,
        "reopen_ready": False,
        "unresolved_started_count": 0,
        "active_lease_count": 0,
        "stale_lease_count": 0,
        "fence_count": 0,
        "ledger_event_count": 0,
    }
    now = time.time()
    try:
        root = _runner_vnext_preflight_safe_root()
        ledger = _runner_vnext_preflight_safe_file(
            os.environ.get(RUNNER_VNEXT_LEDGER_DB_ENV, ""),
            root,
            "preflight_ledger_invalid",
        )
        lease = _runner_vnext_preflight_safe_file(
            os.environ.get(RUNNER_VNEXT_LEASE_DB_ENV, ""),
            root,
            "preflight_lease_invalid",
        )
        if ledger == lease:
            raise RuntimeError("preflight_store_path_collision")
        ledger_data = _runner_vnext_readonly_db_reconciled(ledger, "ledger", now)
        lease_data = _runner_vnext_readonly_db_reconciled(lease, "lease", now)
        store_fields.update(ledger_data)
        store_fields.update(lease_data)
        store_fields["ledger_file_backed"] = True
        store_fields["lease_file_backed"] = True
    except (OSError, RuntimeError):
        blockers.append("persistent_store_preflight_failed")
        root = None
    status_lines.extend(
        [
            f"ledger_file_backed={str(bool(store_fields['ledger_file_backed'])).lower()}",
            f"lease_file_backed={str(bool(store_fields['lease_file_backed'])).lower()}",
            f"reopen_ready={str(bool(store_fields['reopen_ready'])).lower()}",
            f"unresolved_started_count={int(store_fields['unresolved_started_count'])}",
            f"active_lease_count={int(store_fields['active_lease_count'])}",
            f"stale_lease_count={int(store_fields['stale_lease_count'])}",
            f"fence_count={int(store_fields['fence_count'])}",
            f"ledger_event_count={int(store_fields['ledger_event_count'])}",
        ]
    )
    if int(store_fields["unresolved_started_count"]) != 0:
        blockers.append("unresolved_started_operations")
    try:
        if root is None:
            raise RuntimeError("preflight_state_root_unavailable")
        attestation_status, attestation_fresh = _runner_vnext_preflight_attestation(
            root, now
        )
    except RuntimeError as exc:
        attestation_status = "missing_or_invalid"
        attestation_fresh = False
        blockers.append(str(exc))
    status_lines.extend(
        [
            f"attestation_status={attestation_status}",
            f"attestation_fresh={str(attestation_fresh).lower()}",
        ]
    )
    if not attestation_fresh:
        blockers.append("external_attestation_not_fresh")
    route_ready = False
    route_count = 0
    unmapped = 0
    route_digest = "missing"
    try:
        proof = authoritative_route_inventory_proof()
        routes = proof.get("routes")
        expected_pairs = {
            ("code_generation", "codegen"),
            ("validation", "validation"),
            ("publish_only", "publication"),
            ("runtime_only", "control"),
            ("recovery", "recovery"),
            ("merge", "merge"),
            ("diagnostic", "diagnostic"),
        }
        observed_pairs = (
            {(str(item.get("route")), str(item.get("operation"))) for item in routes}
            if isinstance(routes, list)
            else set()
        )
        route_count = int(proof.get("route_count", 0))
        route_digest = hashlib.sha256(
            json.dumps(proof, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        unmapped = len(expected_pairs - observed_pairs) + len(
            observed_pairs - expected_pairs
        )
        route_ready = (
            proof.get("schema") == "skeleton.runner_vnext_route_inventory.v1"
            and proof.get("authoritative_mode") == "authoritative"
            and proof.get("legacy_decision_fallback") is False
            and route_count == len(expected_pairs)
            and len(observed_pairs) == route_count
            and unmapped == 0
            and all(
                isinstance(item, dict)
                and item.get("route")
                and item.get("operation")
                and item.get("lane")
                and item.get("adapter_id")
                for item in routes
            )
        )
    except (TypeError, ValueError, RunnerVNextAuthorityError):
        blockers.append("route_inventory_probe_failed")
    status_lines.extend(
        [
            f"route_inventory_count={route_count}",
            f"route_inventory_digest={route_digest}",
            f"route_inventory_ready={str(route_ready).lower()}",
            f"unmapped_route_count={unmapped}",
        ]
    )
    if not route_ready:
        blockers.append("route_inventory_not_ready")
    if blockers:
        status_lines.append(f"reason={blockers[0]}")
    return _maintenance_report(
        "DONE" if not blockers else "BLOCKED",
        task_id,
        status_lines,
        "met" if not blockers else "not_met",
    )


def _runner_vnext_prepare_runtime_state_metadata(
    body: str,
) -> tuple[dict[str, str] | None, str | None]:
    allowed_fields = {
        "Mode",
        "Maintenance Task ID",
        "Repository",
        "Expected Main SHA",
        "Idempotency Key",
    }
    values: dict[str, str] = {}
    metadata = _metadata_before_task(body).strip()
    if not metadata:
        return None, "prepare_runtime_state_metadata_missing"
    for raw_line in metadata.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(
            r"(?P<label>[A-Za-z][A-Za-z0-9 ]{0,80}):\s*(?P<value>\S(?:.*\S)?)",
            line,
        )
        if match is None:
            return None, "prepare_runtime_state_noncanonical_metadata"
        label = match.group("label")
        if label not in allowed_fields:
            return None, "prepare_runtime_state_unknown_metadata"
        if label in values:
            return None, "prepare_runtime_state_duplicate_metadata"
        values[label] = match.group("value")
    required = {"Mode", "Maintenance Task ID", "Repository", "Expected Main SHA"}
    if not required <= set(values):
        return None, "prepare_runtime_state_required_metadata_missing"
    if values["Mode"] != RUNTIME_MAINTENANCE_MODE:
        return None, "prepare_runtime_state_mode_mismatch"
    if values["Maintenance Task ID"] != RUNNER_VNEXT_PREPARE_RUNTIME_STATE_TASK_ID:
        return None, "prepare_runtime_state_task_id_mismatch"
    if values["Repository"] != REPO:
        return None, "prepare_runtime_state_repository_mismatch"
    if re.fullmatch(r"[0-9a-f]{40}", values["Expected Main SHA"]) is None:
        return None, "prepare_runtime_state_expected_main_sha_invalid"
    idempotency = values.get("Idempotency Key")
    if idempotency is not None and re.fullmatch(
        r"[A-Za-z0-9._:-]{1,128}", idempotency
    ) is None:
        return None, "prepare_runtime_state_idempotency_invalid"
    return values, None


def _runner_vnext_prepare_is_fixed_path(path: Path, fixed: Path) -> bool:
    return path == fixed or str(path) == str(fixed)


def _runner_vnext_prepare_root_owner_spec() -> tuple[str, str]:
    return str(os.geteuid()), str(os.getegid())


def _runner_vnext_prepare_validate_fixed_privileged_parent(
    parent: Path, *, reason: str
) -> None:
    try:
        parent_info = parent.lstat()
    except OSError as exc:
        raise RuntimeError(reason) from exc
    if (
        stat.S_ISLNK(parent_info.st_mode)
        or not stat.S_ISDIR(parent_info.st_mode)
        or parent_info.st_uid != 0
        or stat.S_IMODE(parent_info.st_mode) & 0o022
    ):
        raise RuntimeError(reason)


def _runner_vnext_prepare_validate_fixed_root_parent(root: Path) -> None:
    if not _runner_vnext_prepare_is_fixed_path(
        root, RUNNER_VNEXT_FIXED_PRIVATE_STATE_ROOT
    ):
        raise RuntimeError("prepare_runtime_state_root_not_fixed")
    if root.parent != RUNNER_VNEXT_FIXED_PRIVATE_STATE_ROOT.parent:
        raise RuntimeError("prepare_runtime_state_root_parent_not_fixed")
    _runner_vnext_prepare_validate_fixed_privileged_parent(
        root.parent,
        reason="prepare_runtime_state_root_parent_unsafe",
    )


def _runner_vnext_prepare_fixed_private_root(root: Path) -> None:
    _runner_vnext_prepare_validate_fixed_root_parent(root)
    owner, group = _runner_vnext_prepare_root_owner_spec()
    code, _output = run_command(
        _non_interactive_sudo(
            "install",
            "-d",
            "-o",
            owner,
            "-g",
            group,
            "-m",
            "0700",
            str(root),
        ),
        timeout=30,
    )
    if code != 0:
        raise RuntimeError("prepare_runtime_state_root_sudo_failed")


def _runner_vnext_prepare_validate_root(root: Path) -> tuple[Path, bool]:
    existed = os.path.lexists(root)
    if existed:
        info = root.lstat()
        if (
            stat.S_ISLNK(info.st_mode)
            or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700
        ):
            raise RuntimeError("prepare_runtime_state_root_unsafe")
    info = root.lstat()
    resolved = root.resolve(strict=True)
    if (
        stat.S_ISLNK(info.st_mode)
        or not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) != 0o700
    ):
        raise RuntimeError("prepare_runtime_state_root_unsafe")
    return resolved, not existed


def _runner_vnext_prepare_safe_root(
    root: Path,
    *,
    on_mutation: Callable[[], None] | None = None,
) -> tuple[Path, bool]:
    existed = os.path.lexists(root)
    if not existed and _runner_vnext_prepare_is_fixed_path(
        root, RUNNER_VNEXT_FIXED_PRIVATE_STATE_ROOT
    ):
        _runner_vnext_prepare_fixed_private_root(root)
        if on_mutation is not None:
            on_mutation()
    elif not existed:
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
        if on_mutation is not None:
            on_mutation()
    resolved, _created = _runner_vnext_prepare_validate_root(root)
    return resolved, not existed


def _runner_vnext_prepare_safe_file(path: Path, root: Path, reason: str) -> Path:
    candidate = path.resolve(strict=True)
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise RuntimeError(reason) from exc
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(candidate, flags)
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600
        ):
            raise RuntimeError(reason)
    finally:
        os.close(fd)
    return candidate


def _runner_vnext_prepare_fixed_env_file_sudo(
    *,
    env_file: Path,
    state_root: Path,
    ledger: Path,
    lease: Path,
    current_mode: str,
) -> None:
    if not _runner_vnext_prepare_is_fixed_path(
        env_file, RUNNER_VNEXT_FIXED_PRIVATE_ENV_FILE
    ):
        raise RuntimeError("prepare_runtime_state_env_file_not_fixed")
    if not _runner_vnext_prepare_is_fixed_path(
        state_root, RUNNER_VNEXT_FIXED_PRIVATE_STATE_ROOT
    ):
        raise RuntimeError("prepare_runtime_state_root_not_fixed")
    if not _runner_vnext_prepare_is_fixed_path(
        ledger, RUNNER_VNEXT_FIXED_PRIVATE_LEDGER_DB
    ):
        raise RuntimeError("prepare_runtime_state_ledger_not_fixed")
    if not _runner_vnext_prepare_is_fixed_path(
        lease, RUNNER_VNEXT_FIXED_PRIVATE_LEASE_DB
    ):
        raise RuntimeError("prepare_runtime_state_lease_not_fixed")
    if env_file.parent != RUNNER_VNEXT_FIXED_PRIVATE_ENV_FILE.parent:
        raise RuntimeError("prepare_runtime_state_env_parent_not_fixed")
    _runner_vnext_prepare_validate_fixed_privileged_parent(
        env_file.parent,
        reason="prepare_runtime_state_env_parent_unsafe",
    )
    script = r'''
from __future__ import annotations
import os
from pathlib import Path
import stat
import sys
import tempfile

MODE_KEY = sys.argv[1]
current_mode = sys.argv[2]
env_file = Path(sys.argv[3])
managed = dict(arg.split("=", 1) for arg in sys.argv[4:])
reason = "prepare_runtime_state_env_file_sudo_failed"
try:
    parent = env_file.parent
    parent_info = parent.lstat()
    if (
        stat.S_ISLNK(parent_info.st_mode)
        or not stat.S_ISDIR(parent_info.st_mode)
        or parent_info.st_uid != 0
        or stat.S_IMODE(parent_info.st_mode) & 0o022
    ):
        raise RuntimeError("prepare_runtime_state_env_parent_unsafe")
    preserved = []
    mode_binding_seen = False
    seen = set()
    if env_file.exists():
        info = env_file.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise RuntimeError("prepare_runtime_state_env_file_unsafe")
        if info.st_size > 65536:
            raise RuntimeError("prepare_runtime_state_env_file_oversize")
        if info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o077:
            raise RuntimeError("prepare_runtime_state_env_file_unsafe")
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in raw_line:
                key, value = raw_line.split("=", 1)
                key = key.strip()
            else:
                key, value = "", ""
            if key == MODE_KEY:
                if mode_binding_seen:
                    raise RuntimeError("prepare_runtime_state_mode_binding_duplicate")
                mode_binding_seen = True
                if value != current_mode:
                    raise RuntimeError("prepare_runtime_state_mode_binding_mismatch")
                preserved.append(raw_line)
                continue
            if key in managed:
                if key in seen:
                    raise RuntimeError("prepare_runtime_state_env_binding_duplicate")
                seen.add(key)
                if value != managed[key]:
                    raise RuntimeError("prepare_runtime_state_env_binding_conflict")
                continue
            preserved.append(raw_line)
    content = "\n".join([*preserved, *(f"{key}={value}" for key, value in managed.items())]).strip() + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{env_file.name}.", suffix=".tmp", dir=str(parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        os.fchown(fd, 0, 0)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, env_file)
        os.chown(env_file, 0, 0)
        os.chmod(env_file, 0o600)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
except Exception as exc:
    token = str(exc) or reason
    if not token.startswith("prepare_runtime_state_"):
        token = reason
    sys.stderr.write(token + "\n")
    raise SystemExit(1)
'''
    code, output = run_command(
        _non_interactive_sudo(
            sys.executable,
            "-c",
            script,
            RUNNER_VNEXT_MODE_ENV,
            current_mode,
            str(env_file),
            f"{RUNNER_VNEXT_STATE_ROOT_ENV}={state_root}",
            f"{RUNNER_VNEXT_LEDGER_DB_ENV}={ledger}",
            f"{RUNNER_VNEXT_LEASE_DB_ENV}={lease}",
        ),
        timeout=30,
    )
    if code != 0:
        reason = output.strip().splitlines()[-1:] or [
            "prepare_runtime_state_env_file_sudo_failed"
        ]
        token = reason[0].strip()
        if not token.startswith("prepare_runtime_state_"):
            token = "prepare_runtime_state_env_file_sudo_failed"
        raise RuntimeError(token)


def _runner_vnext_prepare_env_file(
    *,
    env_file: Path,
    state_root: Path,
    ledger: Path,
    lease: Path,
    current_mode: str,
) -> None:
    if current_mode not in {RUNNER_MODE_OFF, RUNNER_MODE_SHADOW}:
        raise RuntimeError("prepare_runtime_state_vnext_mode_not_off")
    managed_bindings = {
        RUNNER_VNEXT_STATE_ROOT_ENV: str(state_root),
        RUNNER_VNEXT_LEDGER_DB_ENV: str(ledger),
        RUNNER_VNEXT_LEASE_DB_ENV: str(lease),
    }
    if _runner_vnext_prepare_is_fixed_path(
        env_file, RUNNER_VNEXT_FIXED_PRIVATE_ENV_FILE
    ):
        if not _runner_vnext_prepare_is_fixed_path(
            state_root, RUNNER_VNEXT_FIXED_PRIVATE_STATE_ROOT
        ):
            raise RuntimeError("prepare_runtime_state_root_not_fixed")
        if not _runner_vnext_prepare_is_fixed_path(
            ledger, RUNNER_VNEXT_FIXED_PRIVATE_LEDGER_DB
        ):
            raise RuntimeError("prepare_runtime_state_ledger_not_fixed")
        if not _runner_vnext_prepare_is_fixed_path(
            lease, RUNNER_VNEXT_FIXED_PRIVATE_LEASE_DB
        ):
            raise RuntimeError("prepare_runtime_state_lease_not_fixed")
        _runner_vnext_prepare_fixed_env_file_sudo(
            env_file=env_file,
            state_root=state_root,
            ledger=ledger,
            lease=lease,
            current_mode=current_mode,
        )
        return
    parent = env_file.parent
    parent.mkdir(parents=True, exist_ok=True)
    parent_info = parent.lstat()
    if stat.S_ISLNK(parent_info.st_mode) or not stat.S_ISDIR(parent_info.st_mode):
        raise RuntimeError("prepare_runtime_state_env_parent_unsafe")
    preserved: list[str] = []
    seen_managed: set[str] = set()
    if env_file.exists():
        info = env_file.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise RuntimeError("prepare_runtime_state_env_file_unsafe")
        if info.st_size > 65536:
            raise RuntimeError("prepare_runtime_state_env_file_oversize")
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise RuntimeError("prepare_runtime_state_env_file_unsafe")
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in raw_line:
                key, value = raw_line.split("=", 1)
                key = key.strip()
            else:
                key, value = "", ""
            if key == RUNNER_VNEXT_MODE_ENV:
                if RUNNER_VNEXT_MODE_ENV in seen_managed:
                    raise RuntimeError("prepare_runtime_state_mode_binding_duplicate")
                seen_managed.add(RUNNER_VNEXT_MODE_ENV)
                if value != current_mode:
                    raise RuntimeError("prepare_runtime_state_mode_binding_mismatch")
                preserved.append(raw_line)
                continue
            if key in managed_bindings:
                if key in seen_managed:
                    raise RuntimeError("prepare_runtime_state_env_binding_duplicate")
                seen_managed.add(key)
                if value != managed_bindings[key]:
                    raise RuntimeError("prepare_runtime_state_env_binding_conflict")
                continue
            preserved.append(raw_line)
    bindings = [f"{key}={value}" for key, value in managed_bindings.items()]
    content = "\n".join([*preserved, *bindings]).strip() + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{env_file.name}.", suffix=".tmp", dir=str(parent)
    )
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, env_file)
        env_file.chmod(0o600)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def runner_vnext_prepare_runtime_state_v1(
    workdir: str | Path,
    body: str,
) -> str:
    task_id = RUNNER_VNEXT_PREPARE_RUNTIME_STATE_TASK_ID
    status_lines = [
        f"schema={RUNNER_VNEXT_PREPARE_RUNTIME_STATE_SCHEMA}",
        "report_mode=prepare_runtime_state",
        "public_safe=true",
        "runtime_state_prepared=false",
        "authoritative_stores_initialized=false",
        "env_file_bound=false",
        "runner_vnext_mode_written=false",
        "systemd_mutation_performed=false",
        "legacy_runner_touched=false",
    ]
    metadata, metadata_reason = _runner_vnext_prepare_runtime_state_metadata(body)
    expected_sha = metadata["Expected Main SHA"].lower() if metadata else "missing"
    checkout_sha = "missing"
    github_sha = "missing"
    blockers: list[str] = []
    if metadata_reason is not None or metadata is None:
        blockers.append(metadata_reason or "prepare_runtime_state_metadata_invalid")
    try:
        code, output = run_command(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=workdir,
            timeout=15,
        )
        value = output.strip().lower()
        if code != 0 or _HEAD_SHA_RE.fullmatch(value) is None:
            raise RuntimeError("prepare_runtime_state_checkout_head_unavailable")
        checkout_sha = value
    except (OSError, RuntimeError):
        blockers.append("prepare_runtime_state_checkout_head_unavailable")
    try:
        code, output = run_command(
            ["gh", "api", f"repos/{REPO}/commits/main", "--jq", ".sha"],
            cwd=workdir,
            timeout=15,
        )
        value = output.strip().lower()
        if code != 0 or _HEAD_SHA_RE.fullmatch(value) is None:
            raise RuntimeError("prepare_runtime_state_github_main_unavailable")
        github_sha = value
    except (OSError, RuntimeError):
        blockers.append("prepare_runtime_state_github_main_unavailable")

    exact_current_main = (
        expected_sha != "missing"
        and checkout_sha == expected_sha
        and github_sha == expected_sha
    )
    status_lines.extend(
        [
            f"expected_main_sha={expected_sha}",
            f"checkout_head_sha={checkout_sha}",
            f"github_main_sha={github_sha}",
            f"exact_current_main={str(exact_current_main).lower()}",
        ]
    )
    if not exact_current_main:
        blockers.append("prepare_runtime_state_not_exact_current_main")

    configured_mode = os.environ.get(RUNNER_VNEXT_MODE_ENV)
    normalized_mode = (configured_mode or RUNNER_MODE_OFF).strip().lower()
    mode_off = normalized_mode == RUNNER_MODE_OFF
    mode_prepare_allowed = normalized_mode in {RUNNER_MODE_OFF, RUNNER_MODE_SHADOW}
    status_lines.extend(
        [
            f"runner_vnext_mode={normalized_mode}",
            f"runner_vnext_mode_off={str(mode_off).lower()}",
            f"runner_vnext_mode_prepare_allowed={str(mode_prepare_allowed).lower()}",
        ]
    )
    if normalized_mode not in VNEXT_MODES:
        blockers.append("prepare_runtime_state_vnext_mode_invalid")
    elif not mode_prepare_allowed:
        blockers.append("prepare_runtime_state_vnext_mode_not_off")

    state_root_ready = False
    ledger_ready = False
    lease_ready = False
    reopen_ready = False
    env_file_bound = False
    mutation_performed = False
    if not blockers:
        previous_umask = os.umask(0o077)
        try:
            def mark_mutation_performed() -> None:
                nonlocal mutation_performed
                mutation_performed = True

            root, root_created = _runner_vnext_prepare_safe_root(
                RUNNER_VNEXT_PRIVATE_STATE_ROOT,
                on_mutation=mark_mutation_performed,
            )
            mutation_performed = mutation_performed or root_created
            ledger_path = RUNNER_VNEXT_PRIVATE_LEDGER_DB
            lease_path = RUNNER_VNEXT_PRIVATE_LEASE_DB
            if ledger_path == lease_path:
                raise RuntimeError("prepare_runtime_state_store_path_collision")
            stores = build_authoritative_stores(
                RunnerVNextRuntimeConfig(
                    state_root=str(root),
                    ledger_db_path=str(ledger_path),
                    lease_db_path=str(lease_path),
                ),
                clock=time.time,
            )
            stores.close()
            ledger_path.chmod(0o600)
            lease_path.chmod(0o600)
            mutation_performed = True
            ledger = _runner_vnext_prepare_safe_file(
                ledger_path, root, "prepare_runtime_state_ledger_unsafe"
            )
            lease = _runner_vnext_prepare_safe_file(
                lease_path, root, "prepare_runtime_state_lease_unsafe"
            )
            if ledger == lease:
                raise RuntimeError("prepare_runtime_state_store_path_collision")
            now = time.time()
            _runner_vnext_readonly_db_reconciled(ledger, "ledger", now)
            _runner_vnext_readonly_db_reconciled(lease, "lease", now)
            state_root_ready = True
            ledger_ready = True
            lease_ready = True
            reopen_ready = True
            _runner_vnext_prepare_env_file(
                env_file=RUNNER_VNEXT_PRIVATE_ENV_FILE,
                state_root=root,
                ledger=ledger,
                lease=lease,
                current_mode=normalized_mode,
            )
            env_file_bound = True
        except (OSError, RuntimeError, RunnerVNextAuthorityError) as exc:
            blockers.append(str(exc) or "prepare_runtime_state_failed")
        finally:
            os.umask(previous_umask)
    status_lines.extend(
        [
            f"mutation_performed={str(mutation_performed).lower()}",
            f"state_root_ready={str(state_root_ready).lower()}",
            f"ledger_file_backed={str(ledger_ready).lower()}",
            f"lease_file_backed={str(lease_ready).lower()}",
            f"distinct_ledger_lease_stores={str(RUNNER_VNEXT_PRIVATE_LEDGER_DB != RUNNER_VNEXT_PRIVATE_LEASE_DB).lower()}",
            f"reopen_ready={str(reopen_ready).lower()}",
            f"authoritative_stores_initialized={str(ledger_ready and lease_ready).lower()}",
            f"env_file_bound={str(env_file_bound).lower()}",
            f"runtime_state_prepared={str(state_root_ready and ledger_ready and lease_ready and reopen_ready and env_file_bound).lower()}",
        ]
    )

    if blockers:
        status_lines.append(f"reason={blockers[0]}")
    return _maintenance_report(
        "DONE" if not blockers else "BLOCKED",
        task_id,
        status_lines,
        "met" if not blockers else "not_met",
    )


def _runner_vnext_maintenance_selectors(
    body: str, expected_task_id: str
) -> tuple[str, int, str, str, str]:
    allowed_fields = {
        "Mode",
        "Maintenance Task ID",
        "Repository",
        "Target Issue",
        "Expected Binding SHA256",
        "Expected Idempotency Key",
        "Profile",
        "Approval Reference",
        "Operator Approval",
    }
    values: dict[str, str] = {}
    for raw_line in _metadata_before_task(body).splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(
            r"(?P<label>[A-Za-z][A-Za-z0-9 ]{0,80}):\s*(?P<value>\S(?:.*\S)?)",
            line,
        )
        if match is None:
            raise RuntimeError("vnext_selector_noncanonical_metadata")
        label = match.group("label")
        if label not in allowed_fields:
            raise RuntimeError("vnext_selector_unknown_metadata")
        if label in values:
            raise RuntimeError("vnext_selector_duplicate_metadata")
        values[label] = match.group("value")
    if "Approval Reference" in values and "Operator Approval" in values:
        raise RuntimeError("vnext_selector_duplicate_metadata")

    def field(label: str) -> str:
        value = values.get(label)
        if value is None:
            raise RuntimeError("vnext_selector_contract_invalid")
        return value

    if field("Mode") != RUNTIME_MAINTENANCE_MODE:
        raise RuntimeError("vnext_selector_mode_invalid")
    if field("Maintenance Task ID") != expected_task_id:
        raise RuntimeError("vnext_selector_task_id_invalid")
    repository = field("Repository")
    if repository != REPO:
        raise RuntimeError("vnext_selector_repository_invalid")
    issue_text = field("Target Issue")
    if not re.fullmatch(r"[1-9]\d*", issue_text):
        raise RuntimeError("vnext_selector_issue_invalid")
    binding = field("Expected Binding SHA256").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", binding):
        raise RuntimeError("vnext_selector_binding_invalid")
    idempotency = field("Expected Idempotency Key")
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", idempotency):
        raise RuntimeError("vnext_selector_idempotency_invalid")
    profile = field("Profile")
    if profile != RUNNER_VNEXT_EXTERNAL_ATTESTATION_PROFILE:
        raise RuntimeError("vnext_selector_profile_invalid")
    return repository, int(issue_text), binding, idempotency, profile


def runner_vnext_external_attestation(body: str) -> str:
    task_id = RUNNER_VNEXT_EXTERNAL_ATTESTATION_TASK_ID
    try:
        repository, issue, binding, idempotency, profile = (
            _runner_vnext_maintenance_selectors(body, task_id)
        )
        from scripts import runner_vnext_attest

        receipt = runner_vnext_attest.produce_external_attestation(
            repository=repository,
            target_issue=issue,
            expected_binding_sha256=binding,
            expected_idempotency_key=idempotency,
            profile=profile,
        )
        if not isinstance(receipt, dict) or receipt.get("status") != "DONE":
            raise RuntimeError("external_attestation_producer_blocked")
        status_lines = [
            "status=done",
            "public_safe=true",
            "private_snapshot_written=true",
            "mutation_performed=true",
            f"profile={profile}",
            f"binding_sha256={binding}",
            f"attestation_generation={int(receipt.get('generation', 0))}",
            f"expires_at={receipt.get('expires_at', 'missing')}",
        ]
    except (RuntimeError, ValueError, TypeError, OSError):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            ["status=blocked", "public_safe=true", "reason=external_attestation_failed"],
            "not_met",
        )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def runner_vnext_exact_green_canary(body: str) -> str:
    task_id = RUNNER_VNEXT_EXACT_GREEN_CANARY_TASK_ID
    try:
        repository, issue, binding, idempotency, _profile = (
            _runner_vnext_maintenance_selectors(body, task_id)
        )
        from scripts import runner_vnext_poll

        receipt = runner_vnext_poll.run_exact_green_canary(
            repository=repository,
            target_issue=issue,
            expected_binding_sha256=binding,
            expected_idempotency_key=idempotency,
        )
        if not isinstance(receipt, dict) or receipt.get("status") != "DONE":
            return _maintenance_report(
                "BLOCKED",
                task_id,
                ["status=blocked", "public_safe=true", "reason=exact_canary_blocked"],
                "not_met",
            )
        status_lines = [
            "status=done",
            "public_safe=true",
            "mutation_performed=true",
            f"terminal_status={str(receipt.get('terminal_status', 'unknown'))}",
            f"canary_replayed={str(bool(receipt.get('replayed', False))).lower()}",
            f"canary_execution_started={str(bool(receipt.get('execution_started', False))).lower()}",
            f"canary_lease_released={str(bool(receipt.get('lease_released', False))).lower()}",
        ]
    except (RuntimeError, ValueError, TypeError, OSError):
        return _maintenance_report(
            "BLOCKED",
            task_id,
            ["status=blocked", "public_safe=true", "reason=exact_canary_failed"],
            "not_met",
        )
    return _maintenance_report("DONE", task_id, status_lines, "met")


def dispatch_runtime_maintenance_task(
    task_id: str, workdir: str, body: str = ""
) -> str:
    if task_id not in RUNTIME_MAINTENANCE_TASK_IDS:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=maintenance_task_id_not_allowlisted"],
            "not_met",
        )
    try:
        if task_id == RUNNER_VNEXT_READONLY_PREFLIGHT_TASK_ID:
            return runner_vnext_readonly_preflight(workdir)
        if task_id == RUNNER_VNEXT_PREPARE_RUNTIME_STATE_TASK_ID:
            return runner_vnext_prepare_runtime_state_v1(workdir, body)
        if task_id == RUNNER_VNEXT_EXTERNAL_ATTESTATION_TASK_ID:
            return runner_vnext_external_attestation(body)
        if task_id == RUNNER_VNEXT_EXACT_GREEN_CANARY_TASK_ID:
            return runner_vnext_exact_green_canary(body)
        if task_id == "runner_controller_repair_codex_state_mount_v1":
            return runner_controller_repair_codex_state_mount_v1(body)
        if task_id == SKELETON_CONTROL_MCP_HETZNER_ACTIVATE_V1:
            return skeleton_control_mcp_hetzner_activate_v1(body)
        if task_id == RUNNER_CONTROLLER_REFRESH_TRUST_ANCHOR_BUNDLE_V1:
            return runner_controller_refresh_trust_anchor_bundle_v1(body)
        if task_id == RUNNER_CODEX_PRIMARY_HEALTH_PROBE:
            return runner_codex_primary_health_probe(body)
        if task_id == MAIL_GMAIL_PRIMARY_REGISTERED_ACTIVATION:
            return mail_gmail_primary_registered_activation_v1(body)
        if task_id == MAIL_GMAIL_READONLY_CANARY_TASK_ID:
            return mail_gmail_readonly_canary_v1(body)
        if task_id == BUILD_AND_LOCAL_OTA_OPERATION:
            task = _lavalamp_build_and_local_ota_task_from_issue(
                _runtime_maintenance_runner_task(task_id, body),
                body,
            )
            if task is None:
                return _maintenance_report(
                    "BLOCKED",
                    task_id,
                    ["reason=lavalamp_build_and_local_ota_packet_mismatch"],
                    "not_met",
                )
            code, output = RepositoryMaintenanceExecutor().execute(task)
            return output if code == 0 else _maintenance_report(
                "BLOCKED",
                task_id,
                ["reason=lavalamp_build_and_local_ota_executor_failed"],
                "not_met",
            )
        if task_id == SYNC_TELEGRAM_CALLBACK_POLLER_RUNTIME:
            return sync_telegram_callback_poller_runtime(workdir)
        if task_id == ENSURE_TELEGRAM_CALLBACK_LOCAL_CONFIG:
            return ensure_telegram_callback_local_config()
        if task_id == CHECK_SKELETON_FRESHNESS:
            return check_skeleton_freshness()
        if task_id == RUNTIME_SYNC_MAIN:
            return runtime_sync_main(body)
        if task_id == RECOVER_SKELETON_CHECKOUT:
            return recover_skeleton_checkout(body)
        if task_id == ENSURE_PROJECT_CHECKOUT:
            return ensure_project_checkout(body)
        if task_id == VALIDATE_PR_BRANCH:
            try:
                return validate_pr_branch(body)
            except VALIDATE_PR_BRANCH_ROUTE_SAFE_EXCEPTIONS:
                return _maintenance_report(
                    "BLOCKED",
                    task_id,
                    [
                        "step=validate_pr_branch_route status=failed",
                        "reason=validate_pr_branch_route_exception",
                    ],
                    "not_met",
                )
        if task_id == PREFLIGHT_PR_REFRESH:
            return preflight_pr_refresh(body)
        if task_id == HERMES_WORKER_PREFLIGHT:
            return hermes_worker_preflight()
        if task_id == HERMES_MEMORY_GATEWAY_SMOKE:
            return hermes_memory_gateway_smoke()
        if task_id == LOOP_ENGINE_PACKET:
            return loop_engine_packet(body)
        if task_id == MEMPALACE_SYNTHETIC_RUNTIME_SMOKE:
            return mempalace_synthetic_runtime_smoke(body)
        if task_id == PRIVATE_MEMORY_HEALTHCHECK:
            return private_memory_healthcheck(body)
        if task_id == ACTIVATE_FIVE_LAYER_PRIVATE_MEMORY:
            return execute_five_layer_memory_activation(
                body,
                workdir=workdir,
                maintenance_report=_maintenance_report,
            )
        if task_id == HERMES_PRIVATE_MEMORY_BRIDGE_CHECK:
            return hermes_private_memory_bridge_check()
        if task_id == PRIVATE_MEMORY_PHASE_A_INVENTORY:
            return private_memory_phase_a_inventory(body)
        if task_id == INSTALL_GRAPHIFY_RUNTIME:
            return install_graphify_runtime(body)
        if task_id == PREPARE_AUFMASS_PRIVATE_RUNTIME:
            return prepare_aufmass_private_runtime()
        if task_id == RUN_AUFMASS_PRIVATE_DXF_REVIEW:
            return run_aufmass_private_dxf_review(body)
        if task_id == SUMMARIZE_AUFMASS_PRIVATE_REVIEW:
            return summarize_aufmass_private_review(body)
        if task_id == BUILD_AUFMASS_PRIVATE_SHORTLIST:
            return build_aufmass_private_shortlist(body)
        if task_id == BUILD_AUFMASS_PRIVATE_AREA_SCHEDULE:
            return build_aufmass_private_area_schedule(body)
        if task_id == INSPECT_PR_MERGEABILITY:
            return inspect_pr_mergeability(body)
        if task_id == BACKFILL_SKELETON_MEMORY_RECENT:
            return backfill_skeleton_memory_recent()
        if task_id == REPLENISH_RUNNER_QUEUE:
            return replenish_runner_queue(body)
        if task_id == CONTROL_PLANE_SELF_HEALING_RECOVERY:
            return control_plane_self_healing_recovery(body, workdir)
        if task_id == INSPECT_ISSUE_WORKTREE_FOR_PUBLISH:
            return inspect_issue_worktree_for_publish(body)
        if task_id == PUBLISH_ISSUE_WORKTREE_PR:
            return publish_issue_worktree_pr(body)
        if task_id == PUBLISH_EXISTING_ISSUE_WORKTREE:
            return publish_existing_issue_worktree(body)
        if task_id == PUBLISH_ISSUE_WORKTREE_TO_EXISTING_PR:
            return publish_issue_worktree_to_existing_pr(body)
        if task_id == OVERLAY_REGISTERED_WORKTREE_TO_EXISTING_PR:
            return overlay_registered_worktree_to_existing_pr(body)
        if task_id == PUBLISH_REGISTERED_TARGET_FAST_FORWARD:
            return publish_registered_target_fast_forward(body)
        if task_id == PUBLISH_TARGET_PROJECT_ISSUE_WORKTREE_PR:
            return publish_target_project_issue_worktree_pr(body)
        if task_id == PUBLISH_CONTAINER_VALIDATION_WORKTREE:
            return publish_container_validation_worktree(body)
        if task_id == QUARANTINE_STALE_CLEAN_SKELETON_WORKTREES:
            return quarantine_stale_clean_skeleton_worktrees(body)
        if task_id == HOME_EDGE_01_READ_ONLY_DIAGNOSTIC:
            return home_edge_01_read_only_diagnostic()
        if task_id == HOME_EDGE_01_LAN_INVENTORY_READ_ONLY:
            return home_edge_01_lan_inventory_read_only()
        if task_id == HOME_EDGE_AUDIT_PERSIST_V1:
            return home_edge_audit_persist_v1(body)
        if task_id == HOME_EDGE_01_DEBIAN_MEDIA_BOOTSTRAP_V1:
            return home_edge_01_debian_media_bootstrap_v1(body)
        if task_id == HOME_EDGE_01_POST_MIGRATION_RECONCILE_V1:
            return home_edge_01_post_migration_reconcile_v1(body)
        if task_id == HOME_EDGE_01_MEDIA_SOURCE_SNAPSHOT_V1:
            return home_edge_01_media_source_snapshot_v1(body)
        if task_id == HOME_EDGE_01_ESP_LAB_STAGE1_ACTIVATION_V1:
            return home_edge_01_esp_lab_stage1_activation_v1(body)
        if task_id == HOME_EDGE_01_ESP_LAB_STAGE1_SIGNER_INSTALL_V1:
            return home_edge_01_esp_lab_stage1_signer_install_v1(body)
        if task_id == PREPARE_PRIVATE_STATIC_SITE_HANDOFF:
            return _execute_prepare_private_static_site_handoff(body)
        if task_id == DEPLOY_PRIVATE_STATIC_SITE:
            return _execute_deploy_private_static_site(body)
        return check_project_checkout(body)
    except Exception:
        return _maintenance_report(
            "BLOCKED",
            task_id,
            ["reason=maintenance_step_raised"],
            "not_met",
        )


def maintenance_report_is_done(report: str) -> bool:
    return maintenance_report_status(report) == "DONE" and not any(
        line.strip() == "success_criteria=not_met" for line in report.splitlines()
    )


def maintenance_report_status(report: str) -> str:
    text = _ANSI_ESCAPE_RE.sub("", _without_fenced_blocks(report or ""))
    lines = [line for line in text.splitlines() if line.strip()]
    matches: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        match = _MAINTENANCE_TOP_LEVEL_STATUS_RE.match(line)
        if match is not None:
            matches.append((index, match.group(1).upper()))
    if len(matches) != 1:
        return "BLOCKED"
    index, status = matches[0]
    if index not in (0, len(lines) - 1):
        return "BLOCKED"
    return status


def get_pr_merge_state(pr_number: int) -> dict[str, Any]:
    code, output = run_command(
        [
            "gh",
            "pr",
            "view",
            str(pr_number),
            "--repo",
            REPO,
            "--json",
            "number,state,isDraft,mergeable,headRefOid,comments",
        ]
    )
    if code != 0:
        raise RuntimeError(f"gh pr view failed:\n{output}")
    parsed = json.loads(output or "{}")
    if not isinstance(parsed, dict):
        raise RuntimeError("gh pr view returned non-object JSON")
    return parsed


def telegram_approve_audit_matches_request(
    pr_state: dict[str, Any],
    request: TelegramApprovedPrMergeRequest,
) -> bool:
    comments = pr_state.get("comments")
    if not isinstance(comments, list):
        return False

    expected_lines = (
        "Operator event record (Telegram callback stage 1)",
        f"Pull request: #{request.pr_number}",
        "Action: telegram_approve",
        f"Head marker: {request.approved_head_sha[:8]}",
        f"Callback digest: {request.callback_digest}",
        "Result: recorded",
        "Verified approval record: signed_telegram_callback",
        f"Verified head SHA: {request.approved_head_sha}",
    )
    for comment in comments:
        body = comment.get("body") if isinstance(comment, dict) else None
        if isinstance(body, str) and all(line in body.splitlines() for line in expected_lines):
            return True
    return False


def telegram_approve_digest_is_signed(
    request: TelegramApprovedPrMergeRequest,
) -> bool:
    hmac_secret = os.environ.get(TELEGRAM_CALLBACK_HMAC_ENV)
    if not hmac_secret:
        return False
    digest = hmac.new(
        hmac_secret.encode("utf-8"),
        (
            f"tpr1:approve:p{request.pr_number}:"
            f"{request.approved_head_sha[:8]}"
        ).encode("ascii"),
        hashlib.sha256,
    ).hexdigest()[:12]
    return hmac.compare_digest(request.callback_digest, digest)


def _pr_merge_block_reason(
    request: TelegramApprovedPrMergeRequest,
    pr_state: dict[str, Any],
) -> str | None:
    if not telegram_approve_digest_is_signed(request):
        return "Telegram approve callback HMAC signature is invalid."
    if pr_state.get("number") != request.pr_number:
        return "GitHub PR number does not match the approved merge request."
    if str(pr_state.get("state") or "").upper() != "OPEN":
        return "Approved PR is not open."
    if pr_state.get("isDraft") is not False:
        return "Approved PR is still draft."
    if str(pr_state.get("mergeable") or "").upper() != "MERGEABLE":
        return "Approved PR is not mergeable."
    if str(pr_state.get("headRefOid") or "").lower() != request.approved_head_sha:
        return "Approved PR head does not match the Telegram button head."
    if not telegram_approve_audit_matches_request(pr_state, request):
        return "Signed Telegram approve audit does not match this merge request."
    if request.action != TELEGRAM_APPROVED_PR_MERGE_ACTION:
        return "Approved PR merge action is not allowlisted."
    return None


def execute_telegram_approved_pr_merge(
    request: TelegramApprovedPrMergeRequest,
) -> str:
    pr_state = get_pr_merge_state(request.pr_number)
    block_reason = _pr_merge_block_reason(request, pr_state)
    if block_reason is not None:
        return f"BLOCKED: {block_reason}"

    command = [
        "gh",
        "pr",
        "merge",
        str(request.pr_number),
        "--repo",
        REPO,
        "--squash",
        "--match-head-commit",
        request.approved_head_sha,
    ]
    code, _output = run_command(command)
    if code != 0:
        return "BLOCKED: GitHub squash merge failed."
    return (
        f"DONE: Squash merged approved PR #{request.pr_number}.\n"
        f"approved_head_sha={request.approved_head_sha}\n"
        f"merge_action={request.action}"
    )


def process_telegram_approved_pr_merge_issue(
    issue_number: int,
    request: TelegramApprovedPrMergeRequest,
    memory_warning: str | None = None,
    retry_decision: RetryDecision | None = None,
) -> None:
    report = execute_telegram_approved_pr_merge(request)
    status = "DONE" if report.startswith("DONE:") else "BLOCKED"
    if status != "DONE" and retry_decision is not None:
        report = append_retry_fields(report, retry_decision)
    warning = record_runner_executor_result(
        issue_number,
        "skeleton",
        status,
        status,
        "maintenance",
        report,
    )
    report = append_memory_warning(report, warning or memory_warning)
    post_issue_comment(issue_number, report)
    set_issue_label(
        issue_number,
        LABEL_RUNNING,
        LABEL_DONE if status == "DONE" else LABEL_BLOCKED,
    )
    notify_task_finished(issue_number, status, report)


def process_runtime_maintenance_issue(
    issue_number: int,
    task_id: str,
    workdir: str,
    body: str = "",
    memory_warning: str | None = None,
    retry_decision: RetryDecision | None = None,
) -> None:
    task_token = _CURRENT_MAINTENANCE_TASK_ID.set(task_id)
    issue_token = _CURRENT_MAINTENANCE_ISSUE_NUMBER.set(issue_number)
    try:
        report = dispatch_runtime_maintenance_task(task_id, workdir, body)
    finally:
        _CURRENT_MAINTENANCE_ISSUE_NUMBER.reset(issue_token)
        _CURRENT_MAINTENANCE_TASK_ID.reset(task_token)
    status = maintenance_report_status(report)
    if status != "DONE" and retry_decision is not None:
        report = append_retry_fields(report, retry_decision)
    warning = record_runner_executor_result(
        issue_number,
        "skeleton",
        status,
        status,
        "maintenance",
        report,
    )
    report = append_memory_warning(report, warning or memory_warning)
    post_issue_comment(issue_number, report)
    set_issue_label(
        issue_number,
        LABEL_RUNNING,
        LABEL_DONE if status == "DONE" else LABEL_BLOCKED,
    )
    notify_task_finished(issue_number, status, report)
    if task_id == VALIDATE_PR_BRANCH and status in {"DONE", "BLOCKED"}:
        maybe_replenish_runner_queue_after_completion()


def _codegen_dirty_continuation_gate_for_issue(
    *,
    issue_number: int,
    issue_body: str,
    source_repository: str,
    target_repository: str,
    retry_decision: RetryDecision | None,
) -> CodegenDirtyContinuationGate | None:
    if retry_decision is None or not (
        retry_decision.changed_condition or retry_decision.override_used
    ):
        return None
    allowed_files, allowed_reason = _codegen_publish_allowed_files(issue_body)
    if allowed_reason is not None:
        allowed_files = frozenset()
    return CodegenDirtyContinuationGate(
        repository=target_repository,
        source_repository=source_repository,
        issue_number=issue_number,
        expected_branch=issue_branch(issue_number, source_repository),
        allowed_files=allowed_files,
        retry_decision=retry_decision.retry_decision,
    )


def _recoverable_blocked_allowed_files(body: str) -> frozenset[str]:
    allowed_files, allowed_reason = _codegen_publish_allowed_files(body)
    if allowed_reason is not None:
        return frozenset()
    return allowed_files


def _recoverable_blocked_self_heal_decision(
    condition: RetryCondition,
    prior_reports: list[PriorBlockedReport],
    evaluated: RetryDecision,
    issue_body: str,
) -> RetryDecision:
    if not (
        evaluated.retry_decision == ALLOW_FIRST_ATTEMPT
        and evaluated.retry_attempt == 2
    ):
        return evaluated
    if condition.route != ROUTE_CODE_GENERATION:
        return evaluated
    if condition.blocker_reason != "executor_invocation":
        return evaluated
    if not _recoverable_blocked_allowed_files(issue_body):
        return evaluated
    same_condition = [
        report
        for report in prior_reports
        if report.route in (None, ROUTE_CODE_GENERATION)
        and report.condition_signature == evaluated.condition_signature
    ]
    if len(same_condition) != 1:
        return evaluated
    prior = same_condition[0]
    if prior.retry_attempt != 1 or prior.override_token_hash is not None:
        return evaluated
    return RetryDecision(
        retry_decision=ALLOW_ONE_TIME_OVERRIDE,
        retry_attempt=evaluated.retry_attempt,
        blocker_signature=evaluated.blocker_signature,
        route=evaluated.route,
        condition_signature=evaluated.condition_signature,
        override_used=True,
        override_token_hash=RECOVERABLE_BLOCKED_SELF_HEAL_OVERRIDE_HASH,
    )


def _recoverable_blocked_issue_can_be_requeued(
    issue: Mapping[str, Any],
) -> bool:
    if not is_open_task_issue(dict(issue)):
        return False
    labels = _issue_label_names(issue)
    if LABEL_BLOCKED not in labels:
        return False
    if labels & (
        {LABEL_READY, LABEL_RUNNING, LABEL_DONE, LABEL_WAITING_DEPENDENCY}
        | QUEUE_REPLENISHER_NEEDS_OPERATOR_LABELS
    ):
        return False
    body = str(issue.get("body") or "")
    maintenance_mode, maintenance_task_id = extract_runtime_maintenance_task_id(body)
    merge_mode, _merge_request, _merge_reason = extract_telegram_approved_pr_merge_request(
        body
    )
    if runner_task_route(
        maintenance_mode=maintenance_mode,
        maintenance_task_id=maintenance_task_id,
        merge_mode=merge_mode,
    ) != ROUTE_CODE_GENERATION:
        return False
    if code_task_expected_output_block_reason(body) is not None:
        return False
    if not _recoverable_blocked_allowed_files(body):
        return False

    # Only eligible issues need an additional GitHub request.
    prior_comments = get_recoverable_blocked_issue_comments(issue)
    if prior_comments is None:
        return False

    prior_reports = parse_prior_blocked_reports(
        prior_comments,
        trusted_runner_comment_authors(),
    )
    condition = retry_condition_for_issue(
        body,
        ROUTE_CODE_GENERATION,
        None,
        "executor_invocation",
    )
    evaluated = evaluate_retry_policy(condition, prior_reports)
    healed = _recoverable_blocked_self_heal_decision(
        condition,
        prior_reports,
        evaluated,
        body,
    )
    return healed.retry_decision == ALLOW_ONE_TIME_OVERRIDE


def reconcile_recoverable_blocked_codegen_issues(limit: int = 20) -> int:
    reconciled = 0
    for issue in _queue_replenisher_issue_list_for_label(LABEL_BLOCKED):
        number = _queue_replenisher_issue_number(issue)
        if number is None:
            continue
        if not _recoverable_blocked_issue_can_be_requeued(issue):
            continue
        set_issue_label(number, LABEL_BLOCKED, LABEL_READY)
        reconciled += 1
        if reconciled >= limit:
            return reconciled
    return reconciled


def process_issue(
    issue: dict[str, Any],
    workdir: str | None = None,
    source_repository: str = QUEUE_REPOSITORY,
) -> None:
    queue_token = _CURRENT_QUEUE_REPOSITORY.set(source_repository)
    try:
        _process_issue_in_current_queue_context(issue, workdir=workdir)
    finally:
        _CURRENT_QUEUE_REPOSITORY.reset(queue_token)


def _process_issue_in_current_queue_context(
    issue: dict[str, Any], workdir: str | None = None
) -> None:
    global LAST_RUNNER_SHADOW_RECEIPT
    issue_number = int(issue["number"])
    source_repository = _current_queue_repository()
    if not is_open_task_issue(issue):
        return
    labels = _issue_label_names(issue)
    if LABEL_WAITING_DEPENDENCY in labels and LABEL_READY not in labels:
        run_due_codegen_recovery_for_issue(issue_number)
        return

    coordinator_workdir = str(Path(workdir) if workdir is not None else DEFAULT_WORKDIR)
    issue_workdir: str | None = None
    claimed = False
    runner_task: RunnerTask | None = None
    retry_decision: RetryDecision | None = None
    universal_gate_result: UniversalRunnerGateResult | None = None
    try:
        issue_body = issue.get("body") or ""
        fence_reason = task_fence_block_reason(issue_body)
        if fence_reason is not None:
            block_issue(issue_number, fence_reason)
            return
        maintenance_mode, maintenance_task_id = extract_runtime_maintenance_task_id(
            issue_body
        )
        merge_mode, merge_request, merge_reason = (
            extract_telegram_approved_pr_merge_request(issue_body)
        )
        if maintenance_mode and maintenance_task_id is None:
            block_issue(
                issue_number,
                "Runtime maintenance task id is missing. Use `Maintenance Task ID:`.",
            )
            return
        if maintenance_mode and maintenance_task_id not in RUNTIME_MAINTENANCE_TASK_IDS:
            block_issue(
                issue_number,
                f"Runtime maintenance task id `{maintenance_task_id}` is not allowlisted.",
            )
            return
        if merge_mode and merge_request is None:
            block_issue(
                issue_number,
                merge_reason or "Telegram approved merge request is malformed.",
            )
            return
        route = runner_task_route(
            maintenance_mode=maintenance_mode,
            maintenance_task_id=maintenance_task_id,
            merge_mode=merge_mode,
        )
        mode_decision = runner_mode_decision()
        if mode_decision.mode is None:
            block_issue(
                issue_number,
                f"Universal Runner mode check failed: {mode_decision.reason}.",
            )
            return

        if maintenance_mode:
            task_content = ""
        else:
            runner_task, task_reason = extract_runner_task(
                issue_body,
                default_repository=source_repository,
            )
            if runner_task is None:
                if task_reason is not None:
                    if task_reason.startswith("dependency_"):
                        hold_issue_for_dependency(issue_number, task_reason)
                        return
                    block_issue(issue_number, task_reason)
                    return
                if merge_mode:
                    task_content = ""
                else:
                    block_issue(
                        issue_number,
                        "No fenced task block found. Add a fence that starts with ```task.",
                    )
                    return
            else:
                task_content = runner_task.content

        if mode_decision.mode == RUNNER_MODE_SHADOW:
            evaluate_runner_shadow_hook(
                issue_number=issue_number,
                issue_body=issue_body,
                route=route,
                maintenance_task_id=maintenance_task_id,
                runner_task=runner_task,
                merge_request=merge_request,
            )
        elif mode_decision.mode == RUNNER_MODE_OFF:
            LAST_RUNNER_SHADOW_RECEIPT = {
                "schema": "skeleton.runner_shadow_receipt.v1",
                "shadow_status": "not_applicable",
                "semantic_route": None,
                "reason_codes": ["RUNNER_MODE_OFF"],
                "task_envelope_hash": None,
            }

        prior_comments = get_issue_comments(issue)
        vnext_allowed, vnext_reason = evaluate_runner_vnext_cutover_hook(
            issue_number=issue_number,
            issue_body=issue_body,
            route=route,
            maintenance_task_id=maintenance_task_id,
            runner_task=runner_task,
            merge_request=merge_request,
        )
        if not vnext_allowed:
            block_issue(
                issue_number,
                f"Runner vNext GREEN canary blocked execution: {vnext_reason}.",
            )
            return
        if mode_decision.mode == RUNNER_MODE_ENFORCE:
            authority_decision = route_authority_decision_for_issue(
                issue_number=issue_number,
                body=issue_body,
                route=route,
                maintenance_task_id=maintenance_task_id,
                comments=prior_comments,
            )
            if not authority_decision.allowed:
                reason = authority_decision.reason or "approval_authority_denied"
                block_issue(
                    issue_number,
                    f"Route approval authority check failed: {reason}.",
                )
                return
            trusted_approval_references, trusted_protected_approval_references = (
                trusted_runner_approval_references_for_issue(issue_number, prior_comments)
            )
            universal_gate_result = evaluate_universal_runner_gate(
                issue_number=issue_number,
                issue_body=issue_body,
                route=route,
                maintenance_task_id=maintenance_task_id,
                runner_task=runner_task,
                merge_request=merge_request,
                trusted_approval_references=trusted_approval_references,
                trusted_protected_approval_references=trusted_protected_approval_references,
            )
            LAST_RUNNER_SHADOW_RECEIPT = (
                universal_gate_result.receipt.to_public_mapping()
            )
            if (
                universal_gate_result.receipt.shadow_status
                != UNIVERSAL_RUNNER_ALLOWED_STATUS
            ):
                reasons = ",".join(universal_gate_result.receipt.reason_codes)
                block_issue(
                    issue_number,
                    f"Universal Runner enforce gate failed: {reasons}.",
                )
                return
        retry_block_reason = "executor_invocation"
        if route == ROUTE_CODE_GENERATION:
            expected_output_reason = code_task_expected_output_block_reason(issue_body)
            if expected_output_reason is not None:
                retry_condition = retry_condition_for_issue(
                    issue_body,
                    route,
                    maintenance_task_id,
                    expected_output_reason,
                )
                if prior_comments is None:
                    first_decision = evaluate_retry_policy(retry_condition, [])
                    retry_decision = RetryDecision(
                        retry_decision=NEEDS_OPERATOR,
                        retry_attempt=1,
                        blocker_signature=first_decision.blocker_signature,
                        route=route,
                        next_required_action="DIAGNOSE",
                    )
                    report = unverifiable_retry_history_report(retry_decision)
                    post_issue_comment(issue_number, report)
                    set_issue_label(issue_number, LABEL_READY, LABEL_BLOCKED)
                    notify_task_finished(issue_number, "NEEDS_OPERATOR", report)
                    return
                retry_decision = evaluate_retry_policy(
                    retry_condition,
                    parse_prior_blocked_reports(
                        prior_comments, trusted_runner_comment_authors()
                    ),
                    extract_retry_override(issue_body),
                )
                block_issue(
                    issue_number,
                    f"{expected_output_reason}: expected_output is required before code execution.",
                    runner_task=runner_task,
                    retry_decision=retry_decision,
                )
                return
        retry_condition = retry_condition_for_issue(
            issue_body,
            route,
            maintenance_task_id,
            retry_block_reason,
        )
        if prior_comments is None:
            retry_decision = RetryDecision(
                retry_decision=NEEDS_OPERATOR,
                retry_attempt=1,
                blocker_signature=evaluate_retry_policy(retry_condition, []).blocker_signature,
                route=route,
                next_required_action="DIAGNOSE",
            )
            report = unverifiable_retry_history_report(retry_decision)
            post_issue_comment(issue_number, report)
            set_issue_label(issue_number, LABEL_READY, LABEL_BLOCKED)
            notify_task_finished(issue_number, "NEEDS_OPERATOR", report)
            return
        prior_blocked_reports = parse_prior_blocked_reports(
            prior_comments, trusted_runner_comment_authors()
        )
        retry_decision = evaluate_retry_policy(
            retry_condition,
            prior_blocked_reports,
            extract_retry_override(issue_body),
        )
        retry_decision = _recoverable_blocked_self_heal_decision(
            retry_condition,
            prior_blocked_reports,
            retry_decision,
            issue_body,
        )
        if retry_decision.retry_decision in {BLOCK_REPEATED_REASON, NEEDS_OPERATOR}:
            report = repeated_blocker_report(retry_decision)
            warning = record_runner_executor_result(
                issue_number,
                runner_task.target_project if runner_task is not None else "skeleton",
                "NEEDS_OPERATOR",
                "NEEDS_OPERATOR",
                None,
                report,
            )
            post_issue_comment(issue_number, append_memory_warning(report, warning))
            set_issue_label(issue_number, LABEL_READY, LABEL_BLOCKED)
            notify_task_finished(issue_number, "NEEDS_OPERATOR", report)
            return

        if runner_task is not None:
            execution_block_reason = project_execution_block_reason(runner_task)
            if execution_block_reason is not None:
                block_issue(
                    issue_number,
                    execution_block_reason,
                    runner_task=runner_task,
                    retry_decision=retry_decision,
                )
                return
            if runner_task.target_repository != QUEUE_REPOSITORY:
                checkout_block_reason = verify_target_repository_checkout(
                    runner_task.target_repository
                )
                if checkout_block_reason is not None:
                    block_issue(
                        issue_number,
                        checkout_block_reason,
                        runner_task=runner_task,
                        retry_decision=retry_decision,
                    )
                    return

        apply_runner_lane_label(issue_number, runner_task)

        dependencies: tuple[RunnerDependency, ...] = ()
        dependency_gate_required = False
        if runner_task is not None:
            dependencies = runner_task.dependencies
        else:
            dependency_parse_reason: str | None = None
            if _runner_dependency_field_present(issue_body):
                dependencies, dependency_parse_reason = parse_runner_dependencies(
                    issue_body
                )
            if dependency_parse_reason is not None:
                hold_issue_for_dependency(
                    issue_number,
                    dependency_parse_reason,
                    runner_task=runner_task,
                )
                return
        dependency_gate_required = bool(dependencies)
        if dependency_gate_required:
            try:
                live_issue = _live_issue_dependency_state(source_repository, issue_number)
            except (RuntimeError, json.JSONDecodeError) as exc:
                hold_issue_for_dependency(
                    issue_number,
                    str(exc) or "dependency_current_issue_unresolved",
                    runner_task=runner_task,
                )
                return
            live_labels = _issue_label_names(live_issue)
            if LABEL_READY not in live_labels:
                return
            live_body = str(live_issue.get("body") or "")
            if runner_task is not None:
                live_runner_task, live_task_reason = extract_runner_task(
                    live_body,
                    default_repository=source_repository,
                )
                if live_runner_task is None:
                    hold_issue_for_dependency(
                        issue_number,
                        live_task_reason or "dependency_current_task_unresolved",
                        runner_task=runner_task,
                    )
                    return
                runner_task = live_runner_task
                task_content = runner_task.content
                dependencies = runner_task.dependencies
            else:
                dependencies, dependency_parse_reason = parse_runner_dependencies(
                    live_body
                )
                if dependency_parse_reason is not None:
                    hold_issue_for_dependency(
                        issue_number,
                        dependency_parse_reason,
                        runner_task=runner_task,
                    )
                    return
                issue_body = live_body
            reason = runner_dependency_hold_reason(
                issue_number,
                RunnerTask(content="", dependencies=dependencies)
                if runner_task is None and dependencies
                else runner_task,
                repository=source_repository,
            )
            if reason is not None:
                hold_issue_for_dependency(
                    issue_number,
                    reason,
                    runner_task=runner_task,
                )
                return

        if (
            maintenance_mode
            and maintenance_task_id != RECOVER_SKELETON_CHECKOUT
        ):
            clean, status_output = ensure_clean_worktree(coordinator_workdir)
            if not clean:
                block_issue(
                    issue_number,
                    "Runner worktree is not clean before starting.\n\n"
                    f"git status --short:\n```\n{status_output.strip()}\n```",
                    retry_decision=retry_decision,
                )
                return

        set_issue_label(issue_number, LABEL_READY, LABEL_RUNNING)
        claimed = True
        executor_name = "maintenance" if maintenance_mode or merge_mode else "codex"
        pickup_memory_warning = record_runner_task_picked_up(
            issue_number,
            runner_task.target_project if runner_task is not None else "skeleton",
            executor_name,
        )

        if maintenance_mode and maintenance_task_id is not None:
            if (
                mode_decision.mode == RUNNER_MODE_ENFORCE
                and universal_gate_result is not None
                and universal_gate_result.task is not None
            ):
                enforce_registry = build_universal_runner_executor_registry(
                    issue_body=issue_body,
                    coordinator_workdir=coordinator_workdir,
                )
                try:
                    report = str(enforce_registry.dispatch(universal_gate_result.task))
                except RunnerExecutorError as exc:
                    block_issue(
                        issue_number,
                        f"Universal Runner executor dispatch failed: {exc.reason_code}.",
                        remove_label=LABEL_RUNNING,
                        retry_decision=retry_decision,
                    )
                    return
                except Exception:
                    block_issue(
                        issue_number,
                        "Universal Runner executor dispatch failed: EXECUTOR_RAISED.",
                        remove_label=LABEL_RUNNING,
                        retry_decision=retry_decision,
                    )
                    return
                status = maintenance_report_status(report)
                if status != "DONE":
                    report = append_retry_fields(report, retry_decision)
                warning = record_runner_executor_result(
                    issue_number,
                    "skeleton",
                    status,
                    status,
                    universal_gate_result.task.task_kind,
                    report,
                )
                report = append_memory_warning(report, warning or pickup_memory_warning)
                post_issue_comment(issue_number, report)
                set_issue_label(
                    issue_number,
                    LABEL_RUNNING,
                    LABEL_DONE if status == "DONE" else LABEL_BLOCKED,
                )
                notify_task_finished(issue_number, status, report)
                return
            if pickup_memory_warning:
                process_runtime_maintenance_issue(
                    issue_number,
                    maintenance_task_id,
                    coordinator_workdir,
                    issue_body,
                    pickup_memory_warning,
                    retry_decision,
                )
            else:
                process_runtime_maintenance_issue(
                    issue_number,
                    maintenance_task_id,
                    coordinator_workdir,
                    issue_body,
                    retry_decision=retry_decision,
                )
            return
        if merge_mode and merge_request is not None:
            if pickup_memory_warning:
                process_telegram_approved_pr_merge_issue(
                    issue_number, merge_request, pickup_memory_warning, retry_decision
                )
            else:
                process_telegram_approved_pr_merge_issue(
                    issue_number, merge_request, retry_decision=retry_decision
                )
            return

        target_repository = (
            runner_task.target_repository if runner_task is not None else QUEUE_REPOSITORY
        )
        dirty_continuation_gate = _codegen_dirty_continuation_gate_for_issue(
            issue_number=issue_number,
            issue_body=issue_body,
            source_repository=source_repository,
            target_repository=target_repository,
            retry_decision=retry_decision,
        )
        local_target_worktree = target_repository != QUEUE_REPOSITORY
        existing_pr_worktree_request: CodegenExistingPrWorktreeRequest | None = None
        if not local_target_worktree:
            existing_pr_worktree_request, existing_pr_reason = (
                _codegen_existing_pr_worktree_request(issue_body)
            )
            if existing_pr_reason is not None:
                block_issue(
                    issue_number,
                    "Existing PR update requires exact PR head metadata: "
                    f"{existing_pr_reason}.",
                    remove_label=LABEL_RUNNING,
                    runner_task=runner_task,
                    retry_decision=retry_decision,
                )
                return
        if local_target_worktree:
            if runner_task is not None and runner_task.base is not None:
                if source_repository == QUEUE_REPOSITORY:
                    worktree_code, worktree_output, worktree_path = (
                        prepare_target_repository_issue_worktree(
                            target_repository,
                            issue_number,
                            base=runner_task.base,
                            base_sha=runner_task.base_sha,
                            **(
                                {"continuation_gate": dirty_continuation_gate}
                                if dirty_continuation_gate is not None
                                else {}
                            ),
                        )
                    )
                else:
                    worktree_code, worktree_output, worktree_path = (
                        prepare_target_repository_issue_worktree(
                            target_repository,
                            issue_number,
                            source_repository=source_repository,
                            base=runner_task.base,
                            base_sha=runner_task.base_sha,
                            **(
                                {"continuation_gate": dirty_continuation_gate}
                                if dirty_continuation_gate is not None
                                else {}
                            ),
                        )
                    )
            else:
                if source_repository == QUEUE_REPOSITORY:
                    worktree_code, worktree_output, worktree_path = (
                        prepare_target_repository_issue_worktree(
                            target_repository,
                            issue_number,
                            **(
                                {"continuation_gate": dirty_continuation_gate}
                                if dirty_continuation_gate is not None
                                else {}
                            ),
                        )
                    )
                else:
                    worktree_code, worktree_output, worktree_path = (
                        prepare_target_repository_issue_worktree(
                            target_repository,
                            issue_number,
                            source_repository=source_repository,
                            **(
                                {"continuation_gate": dirty_continuation_gate}
                                if dirty_continuation_gate is not None
                                else {}
                            ),
                        )
                    )
        else:
            if existing_pr_worktree_request is not None:
                worktree_code, worktree_output, worktree_path = (
                    prepare_issue_worktree_from_existing_pr_head(
                        issue_number,
                        coordinator_workdir,
                        existing_pr_worktree_request,
                        **(
                            {"continuation_gate": dirty_continuation_gate}
                            if dirty_continuation_gate is not None
                            else {}
                        ),
                    )
                )
            else:
                if dirty_continuation_gate is not None:
                    worktree_code, worktree_output, worktree_path = prepare_issue_branch(
                        issue_number,
                        coordinator_workdir,
                        continuation_gate=dirty_continuation_gate,
                    )
                else:
                    worktree_code, worktree_output, worktree_path = prepare_issue_branch(
                        issue_number, coordinator_workdir
                    )
        if worktree_code != 0:
            block_issue(
                issue_number,
                "Issue worktree preparation failed:\n"
                f"```\n{worktree_output}\n```"
                + issue_workspace_review_note(worktree_path),
                remove_label=LABEL_RUNNING,
                runner_task=runner_task,
                retry_decision=retry_decision,
            )
            return
        issue_workdir = str(worktree_path)
        target_project_recovery_worktree = (
            local_target_worktree
            and worktree_path.name != _source_issue_slug(issue_number, source_repository)
        )

        cleanup_runtime_artifacts(issue_workdir)
        if (
            mode_decision.mode == RUNNER_MODE_ENFORCE
            and universal_gate_result is not None
            and universal_gate_result.task is not None
        ):
            enforce_registry = build_universal_runner_executor_registry(
                task_content=task_content,
                issue_workdir=issue_workdir,
                runner_task=runner_task,
            )
            try:
                dispatch_result = enforce_registry.dispatch(universal_gate_result.task)
            except RunnerExecutorError as exc:
                block_issue(
                    issue_number,
                    f"Universal Runner executor dispatch failed: {exc.reason_code}.",
                    remove_label=LABEL_RUNNING,
                    runner_task=runner_task,
                    retry_decision=retry_decision,
                )
                return
            if (
                isinstance(dispatch_result, tuple)
                and len(dispatch_result) == 2
                and isinstance(dispatch_result[0], int)
                and isinstance(dispatch_result[1], str)
            ):
                codex_code, codex_output = dispatch_result
            else:
                codex_code, codex_output = 0, str(dispatch_result or "")
        else:
            if runner_vnext_authoritative_green_ready():
                if runner_task is None:
                    block_issue(
                        issue_number,
                        "Runner vNext authoritative codegen failed: VNEXT_AUTHORITATIVE_RUNNER_TASK_REQUIRED.",
                        remove_label=LABEL_RUNNING,
                        retry_decision=retry_decision,
                    )
                    return
                metadata = normalized_runner_shadow_metadata(
                    issue_number=issue_number,
                    issue_body=issue_body,
                    route=route,
                    maintenance_task_id=maintenance_task_id,
                    runner_task=runner_task,
                    merge_request=merge_request,
                )
                try:
                    codex_code, codex_output = run_authoritative_vnext_codegen(
                        issue_number=issue_number,
                        task_content=task_content,
                        issue_workdir=issue_workdir,
                        metadata=metadata,
                        legacy_runner_task=runner_task,
                    )
                except (
                    RunnerVNextAuthorityError,
                    RunnerVNextLiveCodegenError,
                    GreenExecutionError,
                    ShadowBlocked,
                ) as exc:
                    reason_code = getattr(exc, "reason_code", "VNEXT_AUTHORITATIVE_METADATA_INVALID")
                    block_issue(
                        issue_number,
                        f"Runner vNext authoritative codegen failed: {reason_code}.",
                        remove_label=LABEL_RUNNING,
                        runner_task=runner_task,
                        retry_decision=retry_decision,
                    )
                    return
            else:
                codex_code, codex_output = run_codex_task(
                    task_content, issue_workdir, runner_task
                )
        cleanup_runtime_artifacts(issue_workdir)
        codex_result = classify_codex_task_result(codex_output, codex_code)
        if is_codegen_unknown_variant_max_failure(codex_output, codex_code):
            recovery_id = record_codegen_runtime_recovery_dependency(
                issue_number, codex_output
            )
            report = report_runner_lane(
                "BLOCKED: Codex runtime metadata decode failed; recovery is pending.\n\n"
                f"failure_class={FailureClass.CODEGEN_RUNTIME_UNHEALTHY.value}\n"
                f"failure_key={_codegen_recovery_failure_key(issue_number)}\n"
                f"recovery_occurrence_id={recovery_id}\n"
                "issue_state=waiting_dependency\n"
                "terminal_block=false",
                runner_task,
            )
            warning = record_runner_executor_result(
                issue_number,
                runner_task.target_project if runner_task is not None else "skeleton",
                FailureClass.CODEGEN_RUNTIME_UNHEALTHY.value,
                "WAITING_DEPENDENCY",
                "codex",
                report,
            )
            post_issue_comment(issue_number, append_memory_warning(report, warning or pickup_memory_warning))
            set_issue_label(issue_number, LABEL_RUNNING, LABEL_WAITING_DEPENDENCY)
            return
        if codex_code != 0:
            block_issue(
                issue_number,
                f"Codex task failed:\n```\n{_blocked_codex_summary(codex_output)}\n```"
                + issue_workspace_review_note(issue_workdir),
                remove_label=LABEL_RUNNING,
                runner_task=runner_task,
                retry_decision=retry_decision,
            )
            return
        if codex_result.status == "BLOCKED":
            report = report_runner_lane(
                blocked_codex_output_report(
                    codex_output,
                    codex_result.marker or "BLOCKED",
                    issue_workdir,
                ),
                runner_task,
            )
            report = append_retry_fields(report, retry_decision)
            warning = record_runner_executor_result(
                issue_number,
                runner_task.target_project if runner_task is not None else "skeleton",
                "BLOCKED",
                "BLOCKED",
                "codex",
                report,
            )
            report = append_memory_warning(report, warning or pickup_memory_warning)
            post_issue_comment(issue_number, report)
            set_issue_label(issue_number, LABEL_RUNNING, LABEL_BLOCKED)
            notify_task_finished(issue_number, "BLOCKED", report)
            maybe_replenish_runner_queue_after_completion()
            return

        cleanup_issue_workspace_after_finalize = True
        if local_target_worktree and runner_task is not None:
            if _codegen_requires_target_publication(issue_body):
                finalized_report, cleanup_issue_workspace_after_finalize = (
                    publish_local_target_worktree_result(
                        issue_number=issue_number,
                        issue_body=issue_body,
                        issue_workdir=issue_workdir,
                        codex_output=codex_output,
                        runner_task=runner_task,
                        source_repository=source_repository,
                    )
                )
            else:
                finalized_report = finalize_local_worktree_success(
                    issue_workdir, codex_output, runner_task
                )
        elif existing_pr_worktree_request is not None:
            finalized_report = finalize_existing_pr_success(
                issue,
                issue_workdir,
                codex_output,
                issue_body,
                existing_pr_worktree_request,
            )
        else:
            finalized_report = finalize_success(issue, issue_workdir, codex_output)
        report = report_runner_lane(finalized_report, runner_task)
        cleanup_runtime_artifacts(issue_workdir)
        if target_project_recovery_worktree and "target_publication=done" not in report:
            cleanup_issue_workspace_after_finalize = False
        if cleanup_issue_workspace_after_finalize:
            if local_target_worktree:
                if target_project_recovery_worktree:
                    cleanup_code, cleanup_output = cleanup_target_repository_issue_worktree_path(
                        target_repository,
                        issue_workdir,
                    )
                elif source_repository == QUEUE_REPOSITORY:
                    cleanup_code, cleanup_output = cleanup_target_repository_issue_worktree(
                        target_repository,
                        issue_number,
                    )
                else:
                    cleanup_code, cleanup_output = cleanup_target_repository_issue_worktree(
                        target_repository,
                        issue_number,
                        source_repository,
                    )
            else:
                cleanup_code, cleanup_output = cleanup_issue_worktree(
                    issue_number, coordinator_workdir
                )
            if cleanup_code != 0:
                raise RuntimeError(
                    "Issue workspace cleanup failed:\n"
                    f"{cleanup_output.strip() or f'exit code {cleanup_code}'}"
                )
        status = runner_report_status(report)
        if status == "BLOCKED":
            report = blocked_final_report(report)
            report = append_retry_fields(report, retry_decision)
        warning = record_runner_executor_result(
            issue_number,
            runner_task.target_project if runner_task is not None else "skeleton",
            status,
            status,
            "codex",
            report,
        )
        report = append_memory_warning(report, warning or pickup_memory_warning)
        if status == "DONE" and not local_target_worktree:
            try:
                continuation = ensure_codegen_pr_validation_continuation(
                    source_issue=issue_number,
                    issue_body=issue_body,
                    report=report,
                )
            except RuntimeError as exc:
                reason = str(exc) or "publication_contract_failure"
                status = "BLOCKED"
                report = report_runner_lane(
                    _maintenance_report(
                        "BLOCKED",
                        "codegen_publication_contract",
                        [
                            f"source_issue={issue_number}",
                            f"reason={reason}",
                            "telegram_notifications=0",
                        ],
                        "not_met",
                    ),
                    runner_task,
                )
                report = append_retry_fields(report, retry_decision)
                warning = record_runner_executor_result(
                    issue_number,
                    runner_task.target_project if runner_task is not None else "skeleton",
                    status,
                    status,
                    "codex",
                    report,
                )
                report = append_memory_warning(report, warning or pickup_memory_warning)
            else:
                if continuation is not None:
                    report = (
                        f"{report.rstrip()}\n"
                        f"validation_continuation={'created' if continuation.created else 'reused'}\n"
                        f"validation_issue={continuation.issue_number or 'unknown'}\n"
                        f"validation_pr={continuation.pr_number}\n"
                        f"validation_head_sha={continuation.head_sha}\n"
                        f"validation_base_sha={continuation.base_sha}"
                    )
        post_issue_comment(issue_number, report)
        set_issue_label(
            issue_number,
            LABEL_RUNNING,
            LABEL_DONE if status == "DONE" else LABEL_BLOCKED,
        )
        notify_task_finished(issue_number, status, report)
        if status in {"DONE", "BLOCKED"}:
            maybe_replenish_runner_queue_after_completion()
    except Exception as exc:
        if issue_workdir is not None:
            cleanup_runtime_artifacts(issue_workdir)
        try:
            remove_label = LABEL_RUNNING if claimed else LABEL_READY
            block_issue(
                issue_number,
                f"Runner error:\nReason: {type(exc).__name__}\n```\n{exc}\n```"
                + (
                    issue_workspace_review_note(issue_workdir)
                    if issue_workdir is not None
                    else ""
                ),
                remove_label=remove_label,
                runner_task=runner_task,
                result_status="ERROR",
                retry_decision=retry_decision,
            )
        except Exception:
            return


def poll_once(workdir: str | None = None) -> int:
    try:
        reconcile_scheduler_on_poll()
    except Exception:
        pass
    try:
        reconcile_terminal_issues_active_execution_labels()
    except Exception:
        pass
    try:
        reconcile_waiting_dependency_issues()
    except Exception:
        pass
    try:
        reconcile_recoverable_blocked_codegen_issues()
    except Exception:
        pass
    source_token = _QUEUE_RECOVERY_SOURCE.set("poll")
    try:
        self_heal_run_now_queue_intake()
    finally:
        _QUEUE_RECOVERY_SOURCE.reset(source_token)
    if not runner_vnext_registered_queue_intake_enabled():
        issues = get_ready_issues()
        for issue in issues:
            process_issue(issue, workdir=workdir)
        return len(issues)

    items = get_ready_issue_items()
    for item in items:
        if item.source_repository == QUEUE_REPOSITORY:
            process_issue(item.issue, workdir=workdir)
        else:
            process_issue(
                item.issue,
                workdir=workdir,
                source_repository=item.source_repository,
            )
    return len(items)


def main() -> None:
    parser = argparse.ArgumentParser(description="Poll GitHub runner task issues.")
    parser.add_argument("--loop", action="store_true", help="poll continuously")
    parser.add_argument("--workdir", default=None, help="repository workdir")
    args = parser.parse_args()

    if args.loop:
        while True:
            poll_once(workdir=args.workdir)
            time.sleep(POLL_INTERVAL)
    else:
        poll_once(workdir=args.workdir)


if __name__ == "__main__":
    main()
