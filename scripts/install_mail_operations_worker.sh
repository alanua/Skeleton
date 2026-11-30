#!/usr/bin/env bash
# Packages only tracked public Python source required for a standalone worker.
# Installation and systemd mutation are PROTECTED operator actions.
set -euo pipefail

SOURCE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_ROOT="${SKELETON_MAIL_INSTALL_ROOT:-/opt/skeleton-mail-operations}"
STATE_ROOT="${SKELETON_MAIL_STATE_ROOT:-/var/lib/skeleton/mail}"
SCHEDULER_ROOT="${SKELETON_MAIL_SCHEDULER_ROOT:-/var/lib/skeleton/scheduler}"
SERVICE_USER="${SKELETON_MAIL_USER:-agent}"
SERVICE_GROUP="${SKELETON_MAIL_GROUP:-agent}"

install -d -m 0755 "$INSTALL_ROOT"
for pkg in core adapters integrations; do
    install -d -m 0755 "$INSTALL_ROOT/$pkg"
    # Copy only version-controlled *.py source. Do not copy caches,
    # credentials, databases, fixtures or any working-tree private files.
    while IFS= read -r -d '' relative; do
        install -d -m 0755 "$(dirname "$INSTALL_ROOT/$relative")"
        install -m 0644 "$SOURCE_ROOT/$relative" "$INSTALL_ROOT/$relative"
    done < <(cd "$SOURCE_ROOT" && git ls-files -z "$pkg/*.py")
done
install -m 0755 "$SOURCE_ROOT/scripts/mail_operations_worker.py" "$INSTALL_ROOT/mail_operations_worker.py"
# Keep the operator-only bootstrap installed across normal code refreshes.
# This copies SOURCE ONLY; it never reads refs, invokes bootstrap or provisions secrets.
install -m 0750 -o root -g root "$SOURCE_ROOT/scripts/mail_reference_index_bootstrap.py" "$INSTALL_ROOT/mail_reference_index_bootstrap.py"
install -m 0644 "$SOURCE_ROOT/docs/MAIL_OPERATIONS.md" "$INSTALL_ROOT/MAIL_OPERATIONS.md"

# Local package import test before touching systemd or the private state dir.
PYTHONDONTWRITEBYTECODE=1 python3 -c "
import sys
sys.path.insert(0, '$INSTALL_ROOT')
import core.mail_runtime, core.mail_state, adapters.gmail_mail_provider
import integrations.mail_scheduler
"

# Activation is deliberately NOT part of installation.
install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$STATE_ROOT"
install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$SCHEDULER_ROOT"
install -m 0644 "$SOURCE_ROOT/ops/systemd/skeleton-mail-operations.service" /etc/systemd/system/skeleton-mail-operations.service
install -m 0644 "$SOURCE_ROOT/ops/systemd/skeleton-mail-operations.timer" /etc/systemd/system/skeleton-mail-operations.timer
systemctl daemon-reload
systemctl disable skeleton-mail-operations.timer >/dev/null 2>&1 || true
