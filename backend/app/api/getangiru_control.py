"""Administrative change broker. Model output is only an untrusted suggestion."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from base64 import b64encode
from collections import Counter

import requests
from flask import Blueprint, current_app, request
from itsdangerous import URLSafeTimedSerializer, BadData

from ..config import Config
from ..auth import is_admin, current_user

control = Blueprint("getangiru_control", __name__)
TARGETS = {"nandutest": ("artex-global", "artex-global-py"),
           "tenondera": ("IApmpy", "iapmpy")}
ACTIONS = {"estado": "status", "activar aviso": "on", "retirar aviso": "off"}
FILE = "getangiru-maintenance.txt"


def remote(url, token="", payload=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    result = requests.request("GET" if payload is None else "PUT", url,
                              headers=headers, json=payload, timeout=8,
                              allow_redirects=False)
    if result.status_code == 429:
        raise requests.HTTPError(response=result)
    if result.status_code not in (200, 201):
        raise ValueError()
    return result.json()


def interpret(prompt):
    import hashlib
    import hmac
    import json
    import secrets
    import time

    root = os.getenv("GETANGIRU_PUSH_SECRET", "").strip()
    if len(root) < 32:
        return ACTIONS.get(prompt.casefold())
    secret = hmac.digest(root.encode(), b"getangiru/control/v1", "sha256")
    ts, nonce = str(int(time.time())), secrets.token_hex(16)
    prefix = (ts + "." + nonce + ".").encode()
    raw = json.dumps({"prompt": prompt}, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json", "X-Time": ts, "X-Nonce": nonce,
               "X-Signature": hmac.new(secret, prefix + raw, hashlib.sha256).hexdigest()}
    with requests.Session() as session:
        session.trust_env = False
        result = session.post("http://sprite-getangiru._peer.internal:18081/v1/control/intent",
                              headers=headers, data=raw, timeout=6, allow_redirects=False)
    if result.status_code != 200:
        raise ValueError()
    data = result.json()
    action = data["action"]
    if action not in ("status", "on", "off", "unknown"):
        raise ValueError()
    proof = hmac.new(secret, b"reply." + prefix + action.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(proof, data["proof"]):
        raise ValueError()
    return action


@control.post("/api/getangiru/control")
def run():
    if not is_admin():
        return {"success": False, "error": "Solo administradores."}, 403
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not isinstance(body.get("target"), str) or body["target"] not in TARGETS:
        return {"success": False, "error": "Destino inválido."}, 400
    target = body["target"]
    repo, app = TARGETS[target]
    base = "https://api.github.com/repos/ricard64x/" + repo
    gh = os.getenv("GETANGIRU_GH_" + target.upper(), "")
    fly = os.getenv("GETANGIRU_FLY_" + target.upper(), "")
    actor = current_user()["id"]
    signer = URLSafeTimedSerializer(current_app.secret_key, salt="getangiru-maintenance-v1")
    try:
        if "confirm" in body:
            if not isinstance(body["confirm"], str) or not gh:
                raise ValueError()
            uid, dest, action, sha = signer.loads(body["confirm"], max_age=180)
            if uid != actor or dest != target or action not in ("on", "off"):
                raise ValueError()
            current_app.logger.info("maintenance requested actor=%s target=%s action=%s", actor, target, action)
            data = remote(base + "/contents/" + FILE, gh, {
                "message": "Maintenance notice " + action, "branch": "main",
                "content": b64encode((action + "\n").encode()).decode(), "sha": sha})
            commit = data["commit"]["sha"]
            current_app.logger.info("maintenance committed actor=%s commit=%s", actor, commit)
            return {"success": True, "message": "GitHub guardó el cambio " + commit[:10] + ". Recargá tras actualizarse la caché."}
        prompt = body.get("prompt")
        if not isinstance(prompt, str) or not 0 < len(prompt.strip()) <= 500:
            raise ValueError()
        action = interpret(prompt.strip())
        if action == "status":
            lines = []
            try:
                lines.append("GitHub main · " + remote(base + "/commits/main", gh)["sha"][:10])
            except requests.HTTPError:
                lines.append("GitHub · límite de consultas alcanzado")
            except (ValueError, requests.RequestException, KeyError, TypeError):
                lines.append("GitHub sin respuesta")
            if fly:
                try:
                    rows = remote("https://api.machines.dev/v1/apps/" + app + "/machines", fly)
                    counts = Counter(row["state"] for row in rows)
                    lines.append("Fly.io · " + (", ".join(f"{n} {s}" for s, n in counts.items()) or "sin máquinas"))
                except (ValueError, requests.RequestException, KeyError, TypeError):
                    lines.append("Fly.io sin respuesta")
            else:
                lines.append("Fly.io sin credencial de lectura")
            return {"success": True, "message": " | ".join(lines)}
        if action not in ("on", "off"):
            return {"success": False, "error": "Usá Estado, Activar aviso o Retirar aviso."}, 400
        if not gh:
            return {"success": False, "error": "Falta la credencial de escritura de GitHub."}, 503
        sha = remote(base + "/contents/" + FILE + "?ref=main", gh)["sha"]
        verb = "Mostrar" if action == "on" else "Retirar"
        return {"success": True, "message": f"{verb} el aviso de mantenimiento en {repo} mediante un commit en main. ¿Confirmás?",
                "ticket": signer.dumps([actor, target, action, sha])}
    except (BadData, ValueError, KeyError, TypeError, requests.RequestException, AttributeError):
        return {"success": False, "error": "No se pudo verificar la operación. Revisá el estado antes de reintentar."}, 409

# Feature requests are private records. They never enter the command interpreter.
STATES = ("Recibida", "En revisión", "Planificada", "Implementada", "Descartada")


@control.route("/api/getangiru/features/<target>", methods=["GET", "POST", "PATCH"])
def features(target):
    if not is_admin():
        return {"success": False, "error": "Solo administradores."}, 403
    if target not in TARGETS:
        return {"success": False, "error": "Destino inválido."}, 400
    body = request.get_json(silent=True) if request.method != "GET" else {}
    if not isinstance(body, dict):
        return {"success": False, "error": "Solicitud inválida."}, 400
    actor = current_user()["id"]
    folder = Path(Config.UPLOAD_FOLDER) / "getangiru"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "features.sqlite3", timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS features (
            id INTEGER PRIMARY KEY AUTOINCREMENT, target TEXT NOT NULL,
            description TEXT NOT NULL, author TEXT NOT NULL, state TEXT NOT NULL,
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_by TEXT,
            updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, version INTEGER DEFAULT 1,
            UNIQUE(target, author, description))""")
        if request.method == "GET":
            before = request.args.get("before", 0, type=int)
            if not 0 <= before < 2**63:
                return {"success": False, "error": "Página inválida."}, 400
            rows = db.execute("""SELECT id,description,state,created,version FROM features
                WHERE target=? AND (?=0 OR id<?) ORDER BY id DESC LIMIT 11""",
                (target, before, before)).fetchall()
            return {"success": True, "items": [dict(row) for row in rows[:10]],
                    "more": len(rows) > 10}, 200, {"Cache-Control": "no-store"}
        if request.method == "POST":
            detail = body.get("description")
            if not isinstance(detail, str) or not 1 <= len(detail.strip()) <= 3000:
                return {"success": False, "error": "Escribí entre 1 y 3000 caracteres."}, 400
            values = (target, actor, detail.strip())
            inserted = db.execute("""INSERT INTO features(target,author,description,state)
                VALUES(?,?,?,?) ON CONFLICT(target,author,description) DO NOTHING""",
                (*values, STATES[0])).rowcount
            row = db.execute("""SELECT id,state FROM features
                WHERE target=? AND author=? AND description=?""", values).fetchone()
            return {"success": True, "created": bool(inserted), **dict(row)}, 201 if inserted else 200
        ident, version, state = body.get("id"), body.get("version"), body.get("state")
        if state not in STATES or any(type(n) is not int or not 0 < n < 2**63 for n in (ident, version)):
            return {"success": False, "error": "Datos inválidos."}, 400
        changed = db.execute("""UPDATE features SET state=?,updated_by=?,updated=CURRENT_TIMESTAMP,
            version=version+1 WHERE id=? AND target=? AND version=?""",
            (state, actor, ident, target, version)).rowcount
        if not changed:
            return {"success": False, "error": "Actualizá la lista antes de continuar."}, 409
        return {"success": True}
