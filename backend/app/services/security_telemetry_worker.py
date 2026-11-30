"""Low-cost, read-only background synchronization of passive Ñandutest metrics.

Only signed pilot metadata is read. This worker NEVER initiates HTTP checks,
creates tasks, increases task permissions, or downloads raw findings.
One process holds the flock lease for the entire worker lifetime.
"""
from __future__ import annotations

import fcntl
import logging
import os
import threading
import time
from pathlib import Path

from .research_approvals import ResearchApprovalStore
from .security_exercise import BridgeUnavailable, NandutestBridge, AssessmentInvalid
from .security_telemetry import SecurityTelemetryStore

_log = logging.getLogger("tenondera.security_telemetry")
_started = False
_start_lock = threading.Lock()


def poll_once(root: str | Path) -> dict:
    """Read only authorized task metadata and store deduplicated metrics."""
    mandates = ResearchApprovalStore(root)
    telemetry = SecurityTelemetryStore(root)
    total = 0
    new_rows = 0
    for grant in mandates.list_all(limit=1000):
        if not grant.get("active") or not grant.get("allow_passive"):
            continue
        try:
            status = NandutestBridge().request(int(grant["task_id"]), "GET")
            if (status.get("task_id") != grant["task_id"]
                    or status.get("approved_domain") != grant["target"]
                    or status.get("mode") != "passive_https"):
                continue
            case = {
                "id": "telemetry_" + grant["id"],
                "target": grant["target"], "task_id": grant["task_id"],
                "owner_id": grant["researcher_id"],
            }
            new_rows += telemetry.observe_ndt(case, status)
            total += 1
        except (AssessmentInvalid, BridgeUnavailable, OSError, ValueError, TypeError):
            # No raw secrets, task payload or targets in logs.
            continue
    return {"mandates_consulted": total, "new_observations": new_rows}


def _loop(root: str | Path):
    base = Path(root) / "security_exercises"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    lockfile = base / "telemetry-worker.lock"
    try:
        with lockfile.open("a+") as handle:
            os.chmod(lockfile, 0o600)
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (OSError, BlockingIOError):
                return
            while True:
                try:
                    poll_once(root)
                except (OSError, RuntimeError, ValueError, TypeError):
                    _log.warning("Security telemetry metadata polling unavailable")
                time.sleep(300)
    except OSError:
        _log.warning("Security telemetry sync cannot obtain persistent lock")


def start_security_telemetry_worker(root: str | Path):
    """Small daemon: sync metadata every 5 minutes, no extra target traffic."""
    global _started
    if os.getenv("SECURITY_TELEMETRY_SYNC_ENABLED", "true").lower() != "true":
        return
    with _start_lock:
        if _started:
            return
        _started = True
        threading.Thread(
            target=_loop, args=(root,), daemon=True,
            name="tenondera-security-telemetry-sync",
        ).start()
