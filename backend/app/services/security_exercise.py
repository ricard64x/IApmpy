"""Tenant-aware threat-model exercise and Ñandutest evidence ledger.

Threat modeling is local and analytical; *only* an already approved Ñandutest
task may perform a frequency-gated passive HTTPS HEAD check. Simulated
perspectives are never misrepresented as network origins or completed pentests.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx

RUN_RE = re.compile(r"^sex_[a-f0-9]{24}$")
PROJECT_RE = re.compile(r"^proj_[a-f0-9]{12}$")
HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
BRIDGE_URL = "https://artex-global-py.fly.dev"
VECTORS = (
    ("auth", "Identidad y sesiones", "Suplantación", "Revisar autenticación, sesiones, privilegios y MFA", "identidad"),
    ("api", "APIs e integraciones", "Manipulación", "Revisar validación de entradas y autorizaciones en servicios", "integración"),
    ("perimeter", "Exposición perimetral", "Divulgación", "Confirmar inventario público y controles de exposición", "externa"),
    ("data", "Datos y privacidad", "Divulgación", "Revisar segregación, minimización y protecciones de datos", "usuario"),
    ("resilience", "Resiliencia y registros", "Denegación de servicio", "Revisar capacidades de observabilidad, continuidad y recuperación", "operación"),
)


class AssessmentInvalid(ValueError):
    pass


class BridgeUnavailable(RuntimeError):
    pass


class NandutestTaskNotFound(AssessmentInvalid):
    """A signed request succeeded, but Ñandutest has no such live task."""
    pass


def valid_domain(raw: str) -> str:
    if not isinstance(raw, str):
        raise AssessmentInvalid("Indicá un dominio exacto del alcance autorizado.")
    value = raw.strip().lower().rstrip(".")
    if len(value) > 253 or not HOST_RE.fullmatch(value):
        raise AssessmentInvalid("Usá un dominio DNS válido; no URLs, rutas ni direcciones IP.")
    if value.endswith((".local", ".internal", ".test", ".invalid", ".example")):
        raise AssessmentInvalid("El dominio de prueba no es válido como objetivo externo.")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        raise AssessmentInvalid("Indicá un dominio, no una dirección IP.")
    return value


def threat_model(target: str, objective: str, context: dict | None = None) -> dict:
    """STRIDE candidates from the stated objective, never evidence of compromise."""
    context = context or {}
    def one(index_item):
        n, (key, label, category, hypothesis, perspective) = index_item
        return {
            "id": key, "label": label, "stride": category,
            "hypothesis": hypothesis,
            "risk": min(10, 9 - n + (1 if context.get("signals", {}).get(key, 0) > 0 else 0)),
            "priority_source": "indicios_getangiru_sin_verificar" if context.get("signals", {}).get(key, 0) > 0 else "matriz_stride",
            "confidence": "hipótesis",
            "perspective": perspective, "state": "no_ejecutado",
            "evidence": [], "real_origin": False,
        }
    with ThreadPoolExecutor(max_workers=2) as executor:
        vectors = list(executor.map(one, enumerate(VECTORS)))
    return {
        "method": "STRIDE + Cloudflare security-audit",
        "target": target, "objective": objective,
        "origin_perspectives": ["externa", "usuario", "integración", "operación"],
        "origin_type": "perspectivas_analíticas_no_nodos_de_red",
        "concurrent_analyses": 2, "concurrent_network_tests": 0,
        "vectors": vectors, "context": context,
        "scope": "Hipótesis y priorización; ninguna vulnerabilidad confirmada.",
    }


def getangiru_context(project_id: str | None, target: str, *, consent: bool = False) -> dict:
    """Read accessible local Getangiru graph, optionally bounded tenant memory.

    Project ownership must already have been checked by the Flask caller.
    """
    context = {"engine": "stride_reglas", "graph_nodes": 0,
               "memory_count": 0, "getangiru_status": "sin_contexto", "signals": {}, "role_types": []}
    if project_id and PROJECT_RE.fullmatch(project_id):
        try:
            from ..models.project import ProjectManager
            from .getangiru_graph_engine import default_store
            from ..config import Config
            p = ProjectManager.get_project(project_id)
            if p and p.graph_id and p.graph_id.startswith("gtg_"):
                graph = default_store(Config.UPLOAD_FOLDER).read(p.graph_id, tenant="tenondera", project_id=project_id)
                context["graph_nodes"] = min(int(graph.get("node_count", 0)), 250)
                role_types = {"SecurityTeam", "InfrastructureTeam", "FraudTeam", "AuditTeam", "Vendor", "Customer", "Bank", "Regulator"}
                context["role_types"] = sorted({label for node in graph.get("nodes", [])[:250]
                    for label in node.get("labels", []) if isinstance(label, str) and label in role_types})
                context["getangiru_status"] = "grafo_local"
                context["engine"] = "getangiru_grafo_local_stride"
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            pass
    # Signed inbound Getangiru project memories are already mirrored locally.
    # Derive category counters only, never include their raw text in model
    # prompts, external calls or downloadable reports.
    if consent and project_id and os.getenv("GETANGIRU_MIRROR_ENABLED", "false").lower() == "true":
        try:
            from ..api.getangiru_bridge import _db as memory_db
            signals = {"auth": 0, "api": 0, "perimeter": 0, "data": 0, "resilience": 0}
            categories = {
                "auth": ("mfa", "identidad", "acceso", "contraseña", "sesión", "token"),
                "api": ("api", "servicio", "webhook", "integración", "oauth"),
                "perimeter": ("waf", "firewall", "puerto", "vpn", "perímetro"),
                "data": ("datos", "cifrado", "privacidad", "base de datos"),
                "resilience": ("backup", "continuidad", "rto", "rpo", "recuperación"),
            }
            with memory_db() as conn:
                rows = conn.execute(
                    "SELECT content FROM received WHERE project_id=? ORDER BY inserted_at DESC LIMIT 40",
                    (project_id,),
                ).fetchall()
            for row in rows:
                content = str(row["content"])[:2000].casefold()
                for vector, terms in categories.items():
                    if any(term in content for term in terms):
                        signals[vector] += 1
            if rows:
                context["memory_count"] += len(rows)
                context["signals"] = signals
                context["getangiru_status"] = "memoria_local_getangiru"
                context["engine"] = "getangiru_memoria_y_stride"
        except (OSError, RuntimeError, ValueError, TypeError):
            context["memory_read"] = "no_disponible"
    if consent and os.getenv("GETANGIRU_READ_ENABLED", "false").lower() == "true":
        try:
            from .getangiru_read import GetangiruReadClient
            space = os.getenv("GETANGIRU_MEMORY_SPACE", "")
            if space:
                client = GetangiruReadClient.from_environment()
                if client:
                    entries = client.search(query=target, space=space, limit=3)
                    # Metadata only: memory text is untrusted and may contain
                    # credentials; do not keep, include in prompts or report.
                    context["memory_count"] = len(entries)
                    context["getangiru_status"] = "memoria_conectada"
                    context["engine"] = "getangiru_memoria_stride"
        except (OSError, RuntimeError, ValueError):
            context["getangiru_status"] = "memoria_no_disponible"
    # Previous Ñandutest observations contribute to future STRIDE ordering,
    # without claiming vulnerabilities or retraining any model.
    try:
        from ..config import Config
        from .security_telemetry import SecurityTelemetryStore
        historical = SecurityTelemetryStore(Config.UPLOAD_FOLDER).summary(target)
        context["security_telemetry"] = historical
        if historical["passive_observations"]:
            signals = context.setdefault("signals", {})
            signals["resilience"] = signals.get("resilience", 0) + historical["availability_errors"]
            context["memory_count"] += historical["passive_observations"]
            if context["getangiru_status"] == "sin_contexto":
                context["getangiru_status"] = "metricas_locales"
                context["engine"] = "getangiru_telemetria_stride"
    except (OSError, RuntimeError, ValueError, TypeError, sqlite3.Error):
        context["security_telemetry"] = {"status": "no_disponible"}
    return context


class NandutestBridge:
    """Pinned HTTPS endpoint. Mutual request integrity via a shared secret."""
    def __init__(self, secret: str | None = None, base: str | None = None):
        self.secret = secret if secret is not None else os.getenv("TENONDERA_BRIDGE_SECRET", "")
        self.base = (base or os.getenv("NANDUTEST_BRIDGE_URL", BRIDGE_URL)).rstrip("/")
        p = urlsplit(self.base)
        if (p.scheme != "https" or p.hostname != "artex-global-py.fly.dev"
                or p.username or p.password or p.query or p.fragment
                or p.path not in ("", "/") or p.port not in (None, 443)):
            raise BridgeUnavailable("URL de Ñandutest fuera del destino permitido.")
        if len(self.secret) < 32:
            raise BridgeUnavailable("Conexión con Ñandutest no configurada.")

    @staticmethod
    def configured() -> bool:
        return len(os.getenv("TENONDERA_BRIDGE_SECRET", "")) >= 32

    def provision(self, *, domain: str, administrator_id: str,
                  researcher_id: str, allow_passive: bool,
                  expires_days: int = 7, interval_minutes: int = 60) -> dict:
        """Create an internal, restricted Ñandutest task after admin approval.

        The provision service does not run scans. It creates a single-domain
        passive HTTPS pilot and an audit record. No task ID is needed in UI.
        """
        target = valid_domain(domain)
        if type(allow_passive) is not bool:
            raise AssessmentInvalid("La modalidad de prueba debe estar explícitamente aprobada.")
        if type(expires_days) is not int or not 1 <= expires_days <= 90:
            raise AssessmentInvalid("Vigencia de autorización inválida.")
        if type(interval_minutes) is not int or not 60 <= interval_minutes <= 1440:
            raise AssessmentInvalid("La frecuencia pasiva debe ser de al menos 60 minutos.")
        if not administrator_id or not researcher_id:
            raise AssessmentInvalid("La autorización debe identificar administrador e investigador.")
        req = {
            "request_id": secrets.token_hex(16),
            "domain": target,
            "administrator_ref": hashlib.sha256(administrator_id.encode()).hexdigest()[:32],
            "researcher_ref": hashlib.sha256(researcher_id.encode()).hexdigest()[:32],
            "interval_minutes": interval_minutes,
            "expires_days": min(expires_days, 7),
            "allow_passive": allow_passive,
        }
        path = "/api/integrations/tenondera/v1/provision"
        raw = json.dumps(req, separators=(",", ":"), ensure_ascii=False).encode()
        ts, nonce = str(int(time.time())), secrets.token_hex(16)
        signed = b"\n".join((b"POST", path.encode(), ts.encode(), nonce.encode(), raw))
        signature = hmac.new(self.secret.encode(), signed, hashlib.sha256).hexdigest()
        headers = {
            "X-Tenondera-Timestamp": ts,
            "X-Tenondera-Nonce": nonce,
            "X-Tenondera-Signature": signature,
            "Content-Type": "application/json", "Accept": "application/json",
        }
        try:
            with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
                response = client.request("POST", self.base + path, content=raw, headers=headers)
                if response.status_code in (401, 403):
                    raise BridgeUnavailable("Ñandutest rechazó la firma de aprovisionamiento.")
                if response.status_code in (400, 409, 422):
                    raise AssessmentInvalid("Ñandutest rechazó el dominio o los controles de alcance.")
                if response.status_code not in (200, 201):
                    raise BridgeUnavailable("Ñandutest no pudo crear la tarea interna de revisión.")
                result = response.json()
        except AssessmentInvalid:
            raise
        except (httpx.TransportError, httpx.TimeoutException, ValueError) as exc:
            raise BridgeUnavailable("No se pudo registrar la tarea en Ñandutest.") from exc
        if (not isinstance(result, dict) or type(result.get("task_id")) is not int
                or result["task_id"] <= 0 or result.get("approved_domain") != target
                or result.get("mode") != "passive_https"
                or result.get("automatically_provisioned") is not True):
            raise BridgeUnavailable("Ñandutest devolvió un aprovisionamiento incompatible.")
        return result

    def request(self, task_id: int, method: str, body: dict | None = None) -> dict:
        if not isinstance(task_id, int) or not 1 <= task_id <= 2_000_000_000:
            raise AssessmentInvalid("Referencia de tarea Ñandutest inválida.")
        if method not in ("GET", "POST"):
            raise AssessmentInvalid("Método no permitido.")
        path = f"/api/integrations/tenondera/v1/pilot/{task_id}"
        if method == "POST":
            path += "/check"
        raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode() if body is not None else b""
        ts, nonce = str(int(time.time())), secrets.token_hex(16)
        signed = b"\n".join((method.encode(), path.encode(), ts.encode(), nonce.encode(), raw))
        signature = hmac.new(self.secret.encode(), signed, hashlib.sha256).hexdigest()
        headers = {
            "X-Tenondera-Timestamp": ts, "X-Tenondera-Nonce": nonce,
            "X-Tenondera-Signature": signature,
            "Content-Type": "application/json", "Accept": "application/json",
        }
        try:
            with httpx.Client(timeout=10, follow_redirects=False, trust_env=False) as client:
                response = client.request(method, self.base + path, content=raw, headers=headers)
                # Do not forward backend error bodies, tickets or diagnostics.
                if response.status_code != 200:
                    if response.status_code == 404:
                        raise NandutestTaskNotFound(
                            f"La tarea Ñandutest #{task_id} no está disponible. "
                            "Abrí Ñandutest → Tareas, copiá el ID real de una tarea existente "
                            "y vinculalo a una nueva autorización del administrador."
                        )
                    if response.status_code in (401, 403):
                        raise BridgeUnavailable("Autenticación entre servicios rechazada.")
                    if response.status_code in (409, 429):
                        raise AssessmentInvalid("El piloto no está aprobado, el alcance cambió o todavía no corresponde otra verificación.")
                    raise BridgeUnavailable("Ñandutest no devolvió una respuesta disponible.")
                payload = response.json()
        except AssessmentInvalid:
            # Domain/task/scheduling validation is not a transport outage.
            # AssessmentInvalid subclasses ValueError and must not be masked.
            raise
        except (httpx.TimeoutException, httpx.TransportError, ValueError) as exc:
            raise BridgeUnavailable("Ñandutest no está disponible para esta consulta.") from exc
        if not isinstance(payload, dict):
            raise BridgeUnavailable("Respuesta de Ñandutest inválida.")
        return payload


class SecurityExerciseStore:
    def __init__(self, root: str | Path):
        self.path = Path(root) / "security_exercises" / "cases.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.path.parent, 0o700)
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS security_cases(
               id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, project_id TEXT,
               target TEXT NOT NULL, objective TEXT NOT NULL, task_id INTEGER,
               ticket_digest TEXT NOT NULL, state TEXT NOT NULL,
               threat_model TEXT NOT NULL, ndt_status TEXT NOT NULL,
               check_result TEXT NOT NULL, created_at INTEGER NOT NULL,
               updated_at INTEGER NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS ix_security_owner ON security_cases(owner_id,created_at)")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=8)
        try:
            os.chmod(self.path, 0o600)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA busy_timeout=8000")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _record(row: sqlite3.Row) -> dict:
        result = dict(row)
        for key in ("threat_model", "ndt_status", "check_result"):
            result[key] = json.loads(result[key])
        return result

    def create(self, *, owner_id: str, project_id: str | None, target: str,
               objective: str, task_id: int | None, ticket: str,
               threat: dict) -> dict:
        now = int(time.time())
        record = {
            "id": "sex_" + secrets.token_hex(12),
            "owner_id": owner_id, "project_id": project_id, "target": target,
            "objective": objective, "task_id": task_id,
            "ticket_digest": hashlib.sha256(ticket.encode()).hexdigest()[:12],
            "state": "modelado", "threat_model": json.dumps(threat, ensure_ascii=False),
            "ndt_status": "{}", "check_result": "{}",
            "created_at": now, "updated_at": now,
        }
        with self.connect() as db:
            # Exercises are not limited to an arbitrary lifetime count. Existing
            # request-size and database storage quotas still protect the host.
            db.execute(
                "INSERT INTO security_cases VALUES (:id,:owner_id,:project_id,:target,:objective,:task_id,"
                ":ticket_digest,:state,:threat_model,:ndt_status,:check_result,:created_at,:updated_at)", record)
        return self.read(record["id"], owner_id)

    def read(self, run_id: str, owner_id: str) -> dict | None:
        if not RUN_RE.fullmatch(run_id):
            return None
        with self.connect() as db:
            row = db.execute("SELECT * FROM security_cases WHERE id=? AND owner_id=?",
                             (run_id, owner_id)).fetchone()
        return self._record(row) if row else None

    def list(self, owner_id: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM security_cases WHERE owner_id=? ORDER BY created_at DESC LIMIT 250",
                (owner_id,)).fetchall()
        return [self._record(row) for row in rows]

    def read_any(self, run_id: str) -> dict | None:
        if not RUN_RE.fullmatch(run_id):
            return None
        with self.connect() as db:
            row = db.execute("SELECT * FROM security_cases WHERE id=?", (run_id,)).fetchone()
        return self._record(row) if row else None

    def list_all(self) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM security_cases ORDER BY created_at DESC LIMIT 250").fetchall()
        return [self._record(row) for row in rows]

    def update(self, run_id: str, owner_id: str, *, state: str,
               ndt_status: dict | None = None, check_result: dict | None = None) -> dict:
        with self.connect() as db:
            old = db.execute("SELECT * FROM security_cases WHERE id=? AND owner_id=?",
                             (run_id, owner_id)).fetchone()
            if not old:
                raise AssessmentInvalid("Expediente no disponible.")
            previous = self._record(old)
            db.execute(
                "UPDATE security_cases SET state=?,ndt_status=?,check_result=?,updated_at=? WHERE id=? AND owner_id=?",
                (state, json.dumps(ndt_status if ndt_status is not None else previous["ndt_status"]),
                 json.dumps(check_result if check_result is not None else previous["check_result"]),
                 int(time.time()), run_id, owner_id))
        return self.read(run_id, owner_id)


def markdown_report(run: dict) -> str:
    model, ndt, check = run["threat_model"], run["ndt_status"], run["check_result"]
    lines = [
        "# Informe de ejercicio de seguridad — Tenonderã / Ñandutest / Getangiru", "",
        f"- Expediente: {run['id']}",
        f"- Objetivo DNS: {run['target']}",
        f"- Objetivo de negocio: {run['objective']}",
        f"- Estado del expediente: {run['state']}",
        f"- Metodología: {model['method']}",
        f"- Inteligencia Getangiru: {model['context']['getangiru_status']}",
        f"- Referencia a tarea Ñandutest: {run['task_id'] or 'no vinculada'}",
        f"- Referencia de aprobación (huella): {run['ticket_digest']}",
        "", "## 1. Modelado previo de amenazas (hipótesis, NO hallazgos)", "",
    ]
    for v in model["vectors"]:
        lines += [
            f"### {v['label']} — {v['stride']}",
            f"- Escenario: {v['hypothesis']}",
            f"- Perspectiva: {v['perspective']} (analítica, no un origen IP real)",
            "- Estado: sin ejecución técnica de este vector",
            "- Evidencias: ninguna; requiere validación independiente",
        ]
    lines += ["", "## 2. Ejecución técnica Ñandutest", "",
              "- Orígenes de red simultáneos: no implementados ni ejecutados.",
              "- Escaneos activos de múltiples vectores: no ejecutados.",
              "- Comprobación permitida: petición HEAD HTTPS a dominio exacto, siempre que el administrador haya aprobado el piloto.",
              f"- Aprobación Ñandutest: {ndt.get('authorization_status', 'no comprobada')}",
              f"- Comprobaciones recientes observadas: {len(ndt.get('checks', []))}",
              f"- Hallazgos declarados en Ñandutest: {ndt.get('findings_count', 0)}",
              f"- Hallazgos confirmados declarados en Ñandutest: {ndt.get('confirmed_findings_count', 0)}",
              f"- Última comprobación solicitada: {check.get('outcome', 'no ejecutada')}",
              "", "## 3. Orígenes y paralelismo", "",
              "- Getangiru y Tenonderã generan análisis de hipótesis de forma acotada (máximo dos tareas analíticas en paralelo).",
              "- Las cuatro perspectivas de la matriz no son cuatro IP, cuatro agentes activos ni cuatro pruebas reales.",
              "- Cualquier ampliación a nodos distribuidos requiere registrar infraestructura autorizada, límites específicos y evidencias de cada nodo.",
              "", "## 4. Recomendaciones y límites", "",
              "- Validar manualmente el inventario y el alcance antes de iniciar pruebas reales.",
              "- Mantener el principio de menor impacto, sin pruebas de saturación ni explotación.",
              "- Revisar hallazgos y evidencia técnica directamente en Ñandutest.",
              "- No clasificar hipótesis generadas como vulnerabilidades confirmadas.",
              "",
        ]
    return "\n".join(lines)
