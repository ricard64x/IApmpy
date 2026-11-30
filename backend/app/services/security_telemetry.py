"""Append-only, evidence-bounded security telemetry used by Getangiru/STRIDE.

This module never learns secret values, transcripts, credentials or raw HTTP
responses. It records sanitized metrics and distinguishs passive observations
from independently validated findings. It does NOT retrain a model automatically.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path


class SecurityTelemetryStore:
    def __init__(self, root: str | Path):
        path = Path(root) / "security_exercises" / "telemetry.sqlite3"
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(path.parent, 0o700)
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS telemetry (
                    event_key TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    target TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    task_id INTEGER,
                    event_type TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    captured_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_telemetry_scope
                    ON telemetry(target,owner_id,captured_at);
                CREATE INDEX IF NOT EXISTS ix_telemetry_case
                    ON telemetry(case_id,captured_at);
            """)

    def connect(self):
        return _TelemetryConnection(self.path)

    def record_event(self, case: dict, kind: str, payload: dict,
                     *, event_key: str | None = None) -> bool:
        if kind not in ("model", "pilot_observation", "passive_check", "bridge_unavailable", "report"):
            return False
        data = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
        if event_key is None:
            event_key = hashlib.sha256(
                (case["id"] + ":" + kind + ":" + data).encode()
            ).hexdigest()
        row = (
            event_key, case["id"], case["target"], case["owner_id"],
            case["task_id"], kind, data, int(time.time()),
        )
        with self.connect() as db:
            cursor = db.execute(
                "INSERT OR IGNORE INTO telemetry VALUES (?,?,?,?,?,?,?,?)", row
            )
        return cursor.rowcount == 1

    def observe_ndt(self, case: dict, ndt_status: dict,
                    check_result: dict | None = None) -> int:
        """Persist one row per Nandutest check; repeated polling is idempotent."""
        written = 0
        task = case.get("task_id")
        for check in ndt_status.get("checks", [])[:50]:
            if not isinstance(check, dict):
                continue
            safe = {
                "checked_at": str(check.get("checked_at", ""))[:45],
                "outcome": str(check.get("outcome", ""))[:24],
                "http_status": _integer(check.get("http_status"), 0, 599),
                "latency_ms": _integer(check.get("latency_ms"), 0, 60000),
                "mode": "passive_https",
            }
            key = hashlib.sha256(
                json.dumps((case["owner_id"], task, safe), sort_keys=True).encode()
            ).hexdigest()
            written += self.record_event(case, "pilot_observation", safe, event_key=key)
        if isinstance(check_result, dict) and check_result:
            safe_result = {
                "outcome": str(check_result.get("outcome", ""))[:24],
                "mode": "passive_https",
                "real_target_tested": check_result.get("real_target_tested") is True,
            }
            # Nandutest supplies the definitive historical checked_at in its
            # passive-check history; this action row is a separate audit trail.
            key = hashlib.sha256((case["id"] + ":" + json.dumps(
                (task, safe_result), sort_keys=True)).encode()).hexdigest()
            written += self.record_event(case, "passive_check", safe_result, event_key=key)
        return written

    def summary(self, target: str, *, owner_id: str | None = None) -> dict:
        query = "SELECT event_type,data_json,captured_at FROM telemetry WHERE target=?"
        params: tuple = (target,)
        if owner_id is not None:
            query += " AND owner_id=?"
            params += (owner_id,)
        # Historical events are retained; summaries sample the recent 5000 for
        # bounded memory/latency and never imply complete lifetime totals.
        query += " ORDER BY captured_at DESC LIMIT 5000"
        with self.connect() as db:
            rows = db.execute(query, params).fetchall()
        checks = 0
        failures = 0
        last_seen = None
        status_codes: dict[str, int] = {}
        for row in rows:
            if row["event_type"] != "pilot_observation":
                continue
            checks += 1
            p = json.loads(row["data_json"])
            code = p.get("http_status", 0)
            if code:
                status_codes[str(code)] = status_codes.get(str(code), 0) + 1
            if p.get("outcome") in ("error", "timeout", "dns_error", "tls_error") or code >= 500:
                failures += 1
            last_seen = max(last_seen or 0, row["captured_at"])
        return {
            "historical_events_sampled": len(rows),
            "passive_observations": checks,
            "availability_errors": failures,
            "http_status_codes": status_codes,
            "last_observed_at": last_seen,
            "evidence_quality": "metrica_pasiva_no_hallazgo_confirmado",
            "model_retrained": False,
        }


class _TelemetryConnection:
    def __init__(self, path: Path):
        self.path = path
        self.connection = None

    def __enter__(self):
        db = sqlite3.connect(str(self.path), timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        self.connection = db
        os.chmod(self.path, 0o600)
        return db

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.connection.commit()
            else:
                self.connection.rollback()
        finally:
            self.connection.close()


def _integer(value, low: int, high: int) -> int:
    try:
        n = int(value)
    except (ValueError, TypeError):
        return 0
    return n if low <= n <= high else 0
