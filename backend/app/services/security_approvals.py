"""Persisted, revocable administrator mandates for Tenonderã researchers.

An approval grants the designated account permission to model threats and use a
specific preconfigured Ñandutest task against an exact domain. It is not an
exemption from Ñandutest's own technical scope or frequency checks.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from pathlib import Path

from .security_exercise import AssessmentInvalid, SecurityExerciseStore, VECTORS, valid_domain

APPROVAL_RE = re.compile(r"^apr_[a-f0-9]{24}$")
VECTORS_ALLOWED = frozenset(row[0] for row in VECTORS)


class SecurityApprovalStore:
    def __init__(self, root: str | Path):
        self.cases = SecurityExerciseStore(root)
        with self.cases.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS security_approvals(
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                approved_by TEXT NOT NULL,
                target TEXT NOT NULL,
                task_id INTEGER,
                project_id TEXT,
                vectors TEXT NOT NULL,
                reference_digest TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                revoked_at INTEGER
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS ix_approval_user ON security_approvals(user_id,revoked_at)")

    @staticmethod
    def _record(row):
        if row is None:
            return None
        value = dict(row)
        value["vectors"] = json.loads(value["vectors"])
        value["active"] = value["revoked_at"] is None
        return value

    def grant(self, *, user_id: str, approved_by: str, target: str,
              task_id: int | None, project_id: str | None,
              vectors: list[str], reference: str = "") -> dict:
        target = valid_domain(target)
        if not isinstance(vectors, list) or not vectors or len(vectors) > len(VECTORS_ALLOWED):
            raise AssessmentInvalid("Seleccioná al menos un vector de revisión.")
        if any(not isinstance(x, str) or x not in VECTORS_ALLOWED for x in vectors):
            raise AssessmentInvalid("Vector de seguridad inválido.")
        if len(set(vectors)) != len(vectors):
            raise AssessmentInvalid("No repitas los vectores.")
        if task_id is not None and (type(task_id) is not int or not 1 <= task_id <= 2_000_000_000):
            raise AssessmentInvalid("Tarea Ñandutest inválida.")
        if not isinstance(reference, str) or len(reference) > 128:
            raise AssessmentInvalid("La referencia de autorización excede 128 caracteres.")
        record = {
            "id": "apr_" + secrets.token_hex(12),
            "user_id": user_id, "approved_by": approved_by, "target": target,
            "task_id": task_id, "project_id": project_id,
            "vectors": json.dumps(vectors, ensure_ascii=False),
            "reference_digest": hashlib.sha256(reference.encode()).hexdigest()[:12] if reference else "",
            "created_at": int(time.time()),
        }
        with self.cases.connect() as db:
            db.execute(
                "INSERT INTO security_approvals(id,user_id,approved_by,target,task_id,project_id,"
                "vectors,reference_digest,created_at) VALUES (:id,:user_id,:approved_by,:target,:task_id,"
                ":project_id,:vectors,:reference_digest,:created_at)",
                record,
            )
        return self.read(record["id"])

    def read(self, approval_id: str):
        if not isinstance(approval_id, str) or not APPROVAL_RE.fullmatch(approval_id):
            return None
        with self.cases.connect() as db:
            row = db.execute("SELECT * FROM security_approvals WHERE id=?", (approval_id,)).fetchone()
        return self._record(row)

    def list(self, user_id: str | None = None, *, offset: int = 0) -> list[dict]:
        if not 0 <= offset <= 1_000_000:
            raise AssessmentInvalid("Página inválida.")
        with self.cases.connect() as db:
            query, params = "SELECT * FROM security_approvals", ()
            if user_id is not None:
                query += " WHERE user_id=?"
                params = (user_id,)
            query += " ORDER BY created_at DESC,id DESC LIMIT 100 OFFSET ?"
            rows = db.execute(query, params + (offset,)).fetchall()
        return [self._record(row) for row in rows]

    def revoke(self, approval_id: str) -> dict | None:
        if not isinstance(approval_id, str) or not APPROVAL_RE.fullmatch(approval_id):
            return None
        with self.cases.connect() as db:
            db.execute(
                "UPDATE security_approvals SET revoked_at=? WHERE id=? AND revoked_at IS NULL",
                (int(time.time()), approval_id),
            )
        return self.read(approval_id)
