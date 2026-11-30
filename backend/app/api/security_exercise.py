"""Administrator grants govern research exercises; researchers never self-approve.

A grant authorizes a named active researcher for one target, existing Ñandutest
task and optional Tenonderã project. Every check verifies the latest grant and
Ñandutest's existing target/scope approval before requesting *passive HTTPS*.
No prompt can change scopes, enable exploitation, bypass rate gates or create
authorization.
"""
from __future__ import annotations

import re
from flask import Blueprint, Response, jsonify, request

from ..auth import is_admin, current_user, can_access_project, get_user
from ..config import Config
from ..services.research_approvals import ResearchApprovalStore
from ..services.security_telemetry import SecurityTelemetryStore
from ..services.security_exercise import (
    AssessmentInvalid, BridgeUnavailable, NandutestBridge,
    SecurityExerciseStore, getangiru_context, markdown_report,
    threat_model, valid_domain, PROJECT_RE,
)

security_exercise_bp = Blueprint("security_exercise", __name__)
TICKET_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9 _./:#-]{7,127}$")


def _err(message, status):
    return jsonify({"success": False, "error": message}), status


def _admin():
    return is_admin() and bool(current_user())


def _researcher():
    user = current_user()
    return bool(user and user.get("role") == "researcher" and user.get("active"))


def _permitted():
    return _admin() or _researcher()


def _store():
    return SecurityExerciseStore(Config.UPLOAD_FOLDER)


def _mandates():
    return ResearchApprovalStore(Config.UPLOAD_FOLDER)


def _metrics():
    return SecurityTelemetryStore(Config.UPLOAD_FOLDER)


def _get(run_id):
    user = current_user()
    if not user or not _permitted():
        return None
    if _admin():
        return _store().read_any(run_id)
    return _store().read(run_id, user["id"])


def _current_grant(case, require_passive=False):
    if _admin():
        return {"id": "administrator", "allow_passive": True}
    if not _researcher() or case["owner_id"] != current_user()["id"]:
        return None
    return _mandates().find_for_scope(
        researcher_id=current_user()["id"],
        target=case["target"], task_id=case["task_id"],
        project_id=case["project_id"],
        require_passive=require_passive,
    )


def _validate_task_link(task_id, target):
    """Read-only validation: require a real Ñandutest task before issuing a mandate."""
    status = NandutestBridge().request(task_id, "GET")
    if status.get("task_id") != task_id or status.get("mode") != "passive_https":
        raise AssessmentInvalid("La tarea de Ñandutest no devolvió un vínculo válido.")
    approved_domain = status.get("approved_domain") or ""
    if approved_domain and approved_domain != target:
        raise AssessmentInvalid(
            "La tarea de Ñandutest está vinculada a otro dominio. "
            "Seleccioná una tarea correspondiente exactamente al objetivo autorizado."
        )
    return status


def _read_bridge(case):
    if case["task_id"] is None:
        raise AssessmentInvalid("Vinculá una tarea existente de Ñandutest para consultar evidencias reales.")
    status = NandutestBridge().request(case["task_id"], "GET")
    if (status.get("approved_domain") != case["target"]
            or status.get("mode") != "passive_https"):
        raise AssessmentInvalid("La tarea Ñandutest no corresponde exactamente al dominio del ejercicio.")
    return status


@security_exercise_bp.get("/capabilities")
def capabilities():
    if not _permitted():
        return _err("Solo el administrador o un investigador habilitado puede usar este módulo.", 403)
    user = current_user()
    grants = _mandates().available(researcher_id=user["id"]) if _researcher() else []
    return jsonify({"success": True, "data": {
        "modeling": "Getangiru (grafo/memoria cuando esté configurado) + STRIDE",
        "analysis_concurrency": 2, "real_network_origins": 1,
        "distributed_network_tests": False,
        "active_exploitation": False,
        "nandutest_bridge_configured": NandutestBridge.configured(),
        "requires_approved_nandutest_task": False,
        "automatic_task_provisioning": True,
        "automatic_passive_checks": True,
        "getangiru_continuous_telemetry": "local_metrics_without_model_retraining",
        "pilot_mode": "passive_https",
        "reports": "markdown_persistente",
        "role": user["role"],
        "administrator_only_approvals": True,
        "researcher_grants": grants,
        "no_repeated_researcher_confirmation": True,
    }})


@security_exercise_bp.get("/approvals")
def list_approvals():
    if not _permitted():
        return _err("Acceso restringido.", 403)
    user = current_user()
    data = _mandates().list_all() if _admin() else _mandates().available(researcher_id=user["id"])
    return jsonify({"success": True, "data": data})


@security_exercise_bp.post("/approvals")
def approve_researcher():
    if not _admin():
        return _err("Solo el administrador puede aprobar investigadores y objetivos.", 403)
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or set(body) - {
        "researcher_id", "target", "task_id", "project_id",
        "expires_days", "allow_passive", "note",
    }:
        return _err("Solicitud de aprobación inválida.", 422)
    researcher_id = body.get("researcher_id")
    if not isinstance(researcher_id, str):
        return _err("Seleccioná un investigador.", 422)
    user = get_user(researcher_id)
    if not user or user.get("role") != "researcher" or not user.get("active"):
        return _err("El usuario no es un investigador activo.", 422)
    # Project linkage is optional. Accept blank whitespace as no project,
    # but require a real, explicitly selected ID when a project is provided.
    raw_project = body.get("project_id")
    if raw_project is None:
        project_id = None
    elif isinstance(raw_project, str):
        project_id = raw_project.strip() or None
    else:
        return _err("Seleccioná un proyecto de la lista o «Sin proyecto».", 422)
    if project_id is not None:
        if not PROJECT_RE.fullmatch(project_id):
            return _err("Seleccioná un proyecto existente de la lista o «Sin proyecto». "
                        "El identificador debe tener el formato proj_ seguido de 12 caracteres hexadecimales; "
                        "no ingreses nombres ni dominios.", 422)
        if not can_access_project(project_id):
            return _err("Ese proyecto no existe o no está disponible. "
                        "Elegí otro proyecto de la lista o «Sin proyecto».", 404)
    try:
        target = valid_domain(body.get("target"))
        task_id = body.get("task_id")
        allow_passive = body.get("allow_passive", True)
        expires_days = body.get("expires_days", 30)
        if type(allow_passive) is not bool or type(expires_days) is not int:
            raise AssessmentInvalid("La modalidad y vigencia deben ser válidas.")
        if task_id is None:
            # Only an authenticated administrator can request this signed
            # privileged provisioning step. No public or researcher route.
            provisioned = NandutestBridge().provision(
                domain=target, administrator_id=current_user()["id"],
                researcher_id=researcher_id, allow_passive=allow_passive,
                expires_days=expires_days, interval_minutes=60,
            )
            task_id = provisioned["task_id"]
        else:
            if type(task_id) is not int or not 1 <= task_id <= 2_000_000_000:
                raise AssessmentInvalid("Referencia de tarea inválida.")
            _validate_task_link(task_id, target)
        grant = _mandates().grant(
            admin_id=current_user()["id"],
            researcher_id=researcher_id,
            target=target,
            task_id=task_id,
            project_id=project_id,
            allow_passive=allow_passive,
            expires_days=expires_days,
            note=body.get("note", ""),
        )
    except AssessmentInvalid as exc:
        return _err(str(exc), 422)
    except BridgeUnavailable:
        return _err("No se puede verificar la tarea en Ñandutest en este momento. "
                    "Revisá la integración antes de aprobar.", 503)
    return jsonify({"success": True, "data": grant}), 201


@security_exercise_bp.post("/approvals/<grant_id>/revoke")
def revoke_researcher(grant_id):
    if not _admin():
        return _err("Solo el administrador puede revocar autorizaciones.", 403)
    if not _mandates().revoke(grant_id=grant_id, actor_id=current_user()["id"]):
        return _err("Autorización inexistente o ya revocada.", 404)
    return jsonify({"success": True, "data": {"revoked": True}})


@security_exercise_bp.get("/cases")
def list_cases():
    if not _permitted():
        return _err("Acceso restringido.", 403)
    user = current_user()
    cases = _store().list_all() if _admin() else _store().list(user["id"])
    return jsonify({"success": True, "data": cases})


@security_exercise_bp.post("/cases")
def create_case():
    if not _permitted():
        return _err("El administrador todavía no habilitó este investigador.", 403)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _err("Se necesita un objeto JSON.", 422)
    if set(body) - {"target", "objective", "project_id", "task_id", "approval_ticket", "confirmed_scope", "getangiru_consent"}:
        return _err("La solicitud incluye campos no reconocidos.", 422)
    try:
        target = valid_domain(body.get("target"))
        objective = body.get("objective")
        if not isinstance(objective, str) or not 10 <= len(objective.strip()) <= 1200:
            raise AssessmentInvalid("Describí el objetivo del ejercicio en 10 a 1200 caracteres.")
        objective = objective.strip()
        project_id = body.get("project_id") or None
        if project_id is not None:
            if not isinstance(project_id, str) or not PROJECT_RE.fullmatch(project_id):
                raise AssessmentInvalid("Proyecto Tenonderã inválido.")
            # For researchers, the exact administrator mandate is the sole
            # exercise-only permission for a shared project. Other project
            # APIs retain their original ownership controls.
            if _admin() and not can_access_project(project_id):
                return _err("Proyecto no disponible para este usuario.", 404)
        task_id = body.get("task_id") or None
        if task_id is not None and (type(task_id) is not int or not 1 <= task_id <= 2_000_000_000):
            raise AssessmentInvalid("ID de tarea Ñandutest inválido.")
        if task_id is None and _admin():
            provisioned = NandutestBridge().provision(
                domain=target, administrator_id=current_user()["id"],
                researcher_id=current_user()["id"], allow_passive=True,
                expires_days=7, interval_minutes=60,
            )
            task_id = provisioned["task_id"]
        ticket = body.get("approval_ticket", "")
        if not isinstance(ticket, str):
            raise AssessmentInvalid("Referencia de aprobación inválida.")
        if _researcher():
            grant = _mandates().find_for_scope(
                researcher_id=current_user()["id"],
                target=target, task_id=task_id, project_id=project_id,
            )
            if not grant:
                return _err("El administrador no aprobó este investigador, dominio y tarea.", 403)
            # A signed administrator mandate is the *only* approval reference
            # needed from a researcher. No ticket or per-step checkbox.
            ticket = grant["id"]
        elif not ticket.strip():
            ticket = "ADMIN:" + current_user()["id"][:48]
        if ticket.strip() and not TICKET_RE.fullmatch(ticket.strip()):
            raise AssessmentInvalid("Referencia opcional de aprobación inválida.")
        context = getangiru_context(project_id, target, consent=body.get("getangiru_consent") is True)
        model = threat_model(target, objective, context=context)
        case = _store().create(
            owner_id=current_user()["id"], project_id=project_id, target=target,
            objective=objective, task_id=task_id, ticket=ticket.strip(), threat=model,
        )
        if _researcher():
            _mandates().record_execution(grant_id=grant["id"], actor_id=current_user()["id"], action="model")
        _metrics().record_event(case, "model", {
            "method": "STRIDE",
            "vector_count": len(model.get("vectors", [])),
            "source": "getangiru_metric_history",
            "network_test": False,
        })
        # A single administrator mandate is enough; the researcher does not
        # have to visit Ñandutest or approve each technical phase again.
        # The remote pilot still enforces exact scope and a >=60 min interval.
        permitted = _admin() or (_researcher() and grant.get("allow_passive") is True)
        if permitted and task_id is not None:
            try:
                status = _read_bridge(case)
                case = _store().update(case["id"], case["owner_id"],
                                       state=case["state"], ndt_status=status)
                _metrics().observe_ndt(case, status)
                if status.get("approved") is True:
                    try:
                        outcome = NandutestBridge().request(task_id, "POST", {"domain": target})
                        latest = _read_bridge(case)
                        case = _store().update(case["id"], case["owner_id"],
                            state="comprobacion_pasiva", ndt_status=latest,
                            check_result=outcome)
                        _metrics().observe_ndt(case, latest, outcome)
                    except AssessmentInvalid:
                        # The Nandutest scheduler may have run already;
                        # never claim a check was executed if it was not.
                        pass
            except (AssessmentInvalid, BridgeUnavailable):
                # Preserve the modeled case and its audit trail even if a
                # passive check is unavailable or outside its lease.
                pass
        return jsonify({"success": True, "data": case}), 201
    except AssessmentInvalid as exc:
        return _err(str(exc), 422)


@security_exercise_bp.get("/cases/<run_id>")
def read_case(run_id):
    if not _permitted():
        return _err("Acceso restringido.", 403)
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    return jsonify({"success": True, "data": case})


@security_exercise_bp.post("/cases/<run_id>/refresh")
def refresh_case(run_id):
    if not _permitted():
        return _err("Acceso restringido.", 403)
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    grant = _current_grant(case)
    if grant is None:
        return _err("Autorización del investigador revocada o vencida.", 403)
    try:
        status = _read_bridge(case)
        updated = _store().update(run_id, case["owner_id"], state=case["state"], ndt_status=status)
        _metrics().observe_ndt(updated, status)
        if _researcher():
            _mandates().record_execution(grant_id=grant["id"], actor_id=current_user()["id"], action="status")
        return jsonify({"success": True, "data": updated})
    except AssessmentInvalid as exc:
        return _err(str(exc), 409)
    except BridgeUnavailable:
        return _err("Ñandutest no respondió a la solicitud firmada. Verificá el servicio y la integración.", 503)


@security_exercise_bp.post("/cases/<run_id>/check")
def request_check(run_id):
    if not _permitted():
        return _err("Acceso restringido.", 403)
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    grant = _current_grant(case, require_passive=True)
    if grant is None:
        return _err("La autorización del administrador fue revocada, venció o no permite comprobaciones.", 403)
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict) or set(body) - {"confirm_passive_check"}:
        return _err("Solicitud inválida.", 422)
    # Compatibility with older clients: optional confirmation is accepted but
    # never required. The administrator's scoped grant is sufficient.
    try:
        status = _read_bridge(case)
        if status.get("approved") is not True:
            return _err("Ñandutest no tiene un piloto vigente para este dominio; el administrador debe configurarlo.", 409)
        outcome = NandutestBridge().request(case["task_id"], "POST", {"domain": case["target"]})
        if outcome.get("mode") != "passive_https" or outcome.get("task_id") != case["task_id"]:
            raise BridgeUnavailable("Ñandutest devolvió una evidencia incompatible.")
        latest = _read_bridge(case)
        updated = _store().update(run_id, case["owner_id"], state="comprobacion_pasiva",
                                  ndt_status=latest, check_result=outcome)
        _metrics().observe_ndt(updated, latest, outcome)
        if _researcher():
            _mandates().record_execution(grant_id=grant["id"], actor_id=current_user()["id"], action="passive_check")
        return jsonify({"success": True, "data": updated})
    except AssessmentInvalid as exc:
        return _err(str(exc), 409)
    except BridgeUnavailable:
        return _err("Ñandutest no pudo completar o verificar esta comprobación. Revisá su servicio.", 503)


@security_exercise_bp.get("/cases/<run_id>/report")
def export_case(run_id):
    if not _permitted():
        return _err("Acceso restringido.", 403)
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    historical = _metrics().summary(case["target"],
        owner_id=None if _admin() else current_user()["id"])
    report_text = markdown_report(case) + (
        "\n## 5. Telemetría histórica y aprendizaje de Getangiru\n\n"
        f"- Observaciones pasivas (muestra reciente): {historical['passive_observations']}\n"
        f"- Errores de disponibilidad observados: {historical['availability_errors']}\n"
        "- Clasificación: métricas técnicas, no vulnerabilidades confirmadas.\n"
        "- Uso: contexto para priorizar evaluaciones posteriores; no reentrenamiento automático del modelo.\n"
    )
    _metrics().record_event(case, "report", {"format": "markdown", "contains_evidence": True})
    response = Response(report_text, mimetype="text/markdown; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="seguridad-{run_id}.md"'
    response.headers["Cache-Control"] = "no-store"
    return response


@security_exercise_bp.get("/metrics")
def security_metrics():
    if not _permitted():
        return _err("Acceso restringido.", 403)
    target = request.args.get("target", "").strip().lower()
    try:
        target = valid_domain(target)
    except AssessmentInvalid:
        return _err("Elegí un dominio autorizado válido.", 422)
    # The target must have an accessible case. A researcher cannot enumerate
    # unrelated organizations' security observations.
    visible = _store().list_all() if _admin() else _store().list(current_user()["id"])
    if not any(case["target"] == target for case in visible):
        return _err("No hay expedientes disponibles para este objetivo.", 404)
    data = _metrics().summary(target, owner_id=None if _admin() else current_user()["id"])
    return jsonify({"success": True, "data": data})
