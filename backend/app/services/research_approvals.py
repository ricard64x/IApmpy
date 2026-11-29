"""Administrator-issued, target-scoped researcher mandates.

One administrative grant authorizes the researcher to prepare and review an
exercise and to request only already-approved passive Ñandutest checks. Grants
cannot alter Ñandutest scope, permit arbitrary destinations, disable frequency
gates, or be forged via prompt text. Revocation takes effect on the next call.
"""
from __future__ import annotations

import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from .security_exercise import AssessmentInvalid, PROJECT_RE, valid_domain

MAX_EXPIRY_DAYS = 90
MIN_EXPIRY_DAYS = 1
GRANT_PREFIX = "sgrant_"


class ResearchApprovalStore:
    def __init__(self, root: str | Path):
        self.path = Path(root) / "security_exercises" / "mandates.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.path.parent, 0o700)
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS mandates(
                id TEXT PRIMARY KEY,
                researcher_id TEXT NOT NULL,
                administrator_id TEXT NOT NULL,
                target TEXT NOT NULL,
                task_id INTEGER NOT NULL,
                project_id TEXT,
                allow_passive INTEGER NOT NULL CHECK(allow_passive IN (0,1)),
                approved_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                revoked_at INTEGER,
                note TEXT NOT NULL DEFAULT ''
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS ix_mandate_researcher ON mandates(researcher_id,expires_at)")
            db.execute("""CREATE TABLE IF NOT EXISTS mandate_events(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mandate_id TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                event TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )""")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=8)
        try:
            os.chmod(self.path, 0o600)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA busy_timeout=8000")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def public(row: sqlite3.Row | dict) -> dict:
        item = dict(row)
        item["allow_passive"] = bool(item["allow_passive"])
        item["active"] = item["revoked_at"] is None and item["expires_at"] > int(time.time())
        return item

    def grant(self, *, admin_id: str, researcher_id: str,
              target: str, task_id: int, project_id: str | None,
              allow_passive: bool, expires_days: int, note: str = "") -> dict:
        domain = valid_domain(target)
        if (type(task_id) is not int or not 1 <= task_id <= 2_000_000_000):
            raise AssessmentInvalid("Indicá el ID positivo de la tarea autorizada en Ñandutest.")
        if (type(expires_days) is not int or
                not MIN_EXPIRY_DAYS <= expires_days <= MAX_EXPIRY_DAYS):
            raise AssessmentInvalid("La vigencia debe ser de 1 a 90 días.")
        if project_id is not None and not PROJECT_RE.fullmatch(project_id):
            raise AssessmentInvalid("El proyecto no tiene un formato válido.")
        if type(allow_passive) is not bool:
            raise AssessmentInvalid("El permiso de comprobaciones debe ser verdadero o falso.")
        if not isinstance(note, str) or len(note) > 256:
            raise AssessmentInvalid("La descripción de la autorización supera 256 caracteres.")
        if not admin_id or not researcher_id:
            raise AssessmentInvalid("Se requieren administrador e investigador.")
        now = int(time.time())
        grant_id = GRANT_PREFIX + secrets.token_hex(12)
        with self.connect() as db:
            db.execute(
                """INSERT INTO mandates(
                id,researcher_id,administrator_id,target,task_id,project_id,
                allow_passive,approved_at,expires_at,revoked_at,note)
                VALUES(?,?,?,?,?,?,?,?,?,NULL,?)""",
                (grant_id, researcher_id, admin_id, domain, task_id,
                 project_id, int(allow_passive), now, now + expires_days*86400, note.strip()))
            db.execute(
                "INSERT INTO mandate_events(mandate_id,actor_id,event,created_at) VALUES(?,?,?,?)",
                (grant_id, admin_id, "approved", now))
            row = db.execute("SELECT * FROM mandates WHERE id=?", (grant_id,)).fetchone()
        return self.public(row)

    def available(self, *, researcher_id: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                """SELECT * FROM mandates WHERE researcher_id=? AND revoked_at IS NULL
                   AND expires_at>? ORDER BY approved_at DESC""",
                (researcher_id, int(time.time()))).fetchall()
        return [self.public(row) for row in rows]

    def list_all(self, limit: int = 250) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM mandates ORDER BY approved_at DESC LIMIT ?", (limit,)).fetchall()
        return [self.public(row) for row in rows]

    def find_for_scope(self, *, researcher_id: str, target: str,
                       task_id: int | None, project_id: str | None,
                       require_passive: bool = False) -> dict | None:
        if task_id is None:
            return None
        with self.connect() as db:
            row = db.execute(
                """SELECT * FROM mandates
                   WHERE researcher_id=? AND target=? AND task_id=?
                     AND ((project_id IS NULL AND ? IS NULL) OR project_id=?)
                     AND revoked_at IS NULL AND expires_at>?
                     AND (allow_passive=1 OR ?=0)
                   ORDER BY approved_at DESC LIMIT 1""",
                (researcher_id, target, task_id, project_id, project_id,
                 int(time.time()), int(require_passive))).fetchone()
        return self.public(row) if row else None

    def revoke(self, *, grant_id: str, actor_id: str) -> bool:
        if not isinstance(grant_id, str) or not grant_id.startswith(GRANT_PREFIX) or len(grant_id) != len(GRANT_PREFIX)+24:
            return False
        now = int(time.time())
        with self.connect() as db:
            cur = db.execute(
                "UPDATE mandates SET revoked_at=? WHERE id=? AND revoked_at IS NULL",
                (now, grant_id))
            if not cur.rowcount:
                return False
            db.execute(
                "INSERT INTO mandate_events(mandate_id,actor_id,event,created_at) VALUES(?,?,?,?)",
                (grant_id, actor_id, "revoked", now))
        return True

    def record_execution(self, *, grant_id: str, actor_id: str, action: str) -> None:
        if action not in ("model", "status", "passive_check"):
            return
        with self.connect() as db:
            db.execute(
                "INSERT INTO mandate_events(mandate_id,actor_id,event,created_at) VALUES(?,?,?,?)",
                (grant_id, actor_id, action, int(time.time())))
