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
    return _bridge_status(task_id, target)


def _bridge_status(task_id, target):
    status = NandutestBridge().request(task_id, "GET")
    if status.get("task_id") != task_id or status.get("mode") != "passive_https":
        raise AssessmentInvalid("La tarea de Ñandutest no devolvió un vínculo válido.")
    approved_domain = status.get("approved_domain") or ""
    if approved_domain and valid_domain(approved_domain) != valid_domain(target):
        raise AssessmentInvalid(
            "La tarea de Ñandutest está vinculada a otro dominio. "
            "Seleccioná una tarea correspondiente exactamente al objetivo autorizado."
        )
    return status


def _read_bridge(case):
    """Consult scope without interpreting absent status fields as a denial.

    A freshly created case has ndt_status={}. Only an authenticated GET that
    explicitly reports approved_domain (including an empty value) can confirm
    the scope state. "Sin consultar" and incomplete responses stay unverified.
    """
    if case["task_id"] is None:
        raise AssessmentInvalid("Vinculá una tarea existente de Ñandutest para consultar evidencias reales.")
    status = _bridge_status(case["task_id"], case["target"])
    unqueried = str(status.get("authorization_status") or "").strip().casefold() in {
        "sin consultar", "sin verificar", "not_checked", "unqueried",
    }
    if unqueried or "approved_domain" not in status:
        return {**status, "authorization_verification": "pending"}
    result = {**status, "authorization_verification": "consulted"}
    if not status.get("approved_domain"):
        result["authorization_issue"] = "missing_approved_domain"
    return result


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
        "requires_approved_nandutest_task": True,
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
        if type(task_id) is not int or not 1 <= task_id <= 2_000_000_000:
            raise AssessmentInvalid("Indicá un ID real y positivo de tarea Ñandutest.")
        _validate_task_link(task_id, target)
        grant = _mandates().grant(
            admin_id=current_user()["id"],
            researcher_id=researcher_id,
            target=target,
            task_id=task_id,
            project_id=project_id,
            allow_passive=body.get("allow_passive", True),
            expires_days=body.get("expires_days", 30),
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
    if set(body) - {"target", "objective", "project_id", "task_id", "approval_ticket", "confirmed_scope", "getangiru_consent", "approval_id"}:
        return _err("La solicitud incluye campos no reconocidos.", 422)
    grant = None
    try:
        if "approval_id" in body:
            if not _researcher() or {"target", "project_id", "task_id"} & body.keys():
                return _err("Seleccioná una autorización sin modificar su alcance.", 422)
            approval_id = body["approval_id"]
            if not isinstance(approval_id, str) or not TICKET_RE.fullmatch(approval_id):
                return _err("Autorización inválida.", 422)
            grant = next((
                item for item in _mandates().available(researcher_id=current_user()["id"])
                if item["id"] == approval_id
            ), None)
            if grant is None:
                return _err("La autorización no está vigente o no está asignada a este investigador.", 403)
            body = {
                **body, "target": grant["target"], "project_id": grant["project_id"],
                "task_id": grant["task_id"],
            }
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
        ticket = body.get("approval_ticket", "")
        if not isinstance(ticket, str):
            raise AssessmentInvalid("Referencia de aprobación inválida.")
        if _researcher():
            if grant is None:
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
        if status.get("authorization_verification") != "consulted":
            return _err("Autorización pendiente de verificar con Ñandutest.", 409)
        if status.get("authorization_issue") == "missing_approved_domain":
            return _err("La tarea vinculada todavía no tiene un dominio aprobado en Ñandutest.", 409)
        if status.get("approved") is not True:
            return _err("Ñandutest no tiene un piloto vigente para este dominio; el administrador debe configurarlo.", 409)
        outcome = NandutestBridge().request(case["task_id"], "POST", {"domain": case["target"]})
        if outcome.get("mode") != "passive_https" or outcome.get("task_id") != case["task_id"]:
            raise BridgeUnavailable("Ñandutest devolvió una evidencia incompatible.")
        latest = _read_bridge(case)
        updated = _store().update(run_id, case["owner_id"], state="comprobacion_pasiva",
                                  ndt_status=latest, check_result=outcome)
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
    response = Response(markdown_report(case), mimetype="text/markdown; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="seguridad-{run_id}.md"'
    response.headers["Cache-Control"] = "no-store"
    return response
