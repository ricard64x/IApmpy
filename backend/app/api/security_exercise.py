"""Tenonderã security exercises: administrator grants one scoped mandate per researcher.

One admin approval covers repeated exercises within that exact scope, until
revoked. Real checks still use Ñandutest's independently enforced pilot gates.
"""
from __future__ import annotations

import re
from flask import Blueprint, Response, jsonify, request

from ..auth import is_admin, current_user, can_access_project, get_user, project_owner
from ..config import Config
from ..services.security_approvals import SecurityApprovalStore, VECTORS_ALLOWED
from ..services.security_exercise import (
    AssessmentInvalid, BridgeUnavailable, NandutestBridge,
    SecurityExerciseStore, getangiru_context, markdown_report,
    threat_model, valid_domain, PROJECT_RE,
)

security_exercise_bp = Blueprint("security_exercise", __name__)


def _err(message, status):
    return jsonify({"success": False, "error": message}), status


def _uid():
    user = current_user()
    return user["id"] if user else None


def _store():
    return SecurityExerciseStore(Config.UPLOAD_FOLDER)


def _approval_store():
    return SecurityApprovalStore(Config.UPLOAD_FOLDER)


def _get(run_id):
    if not _uid():
        return None
    return _store().read(run_id, None if is_admin() else _uid())


def _mandate(case):
    """Re-check durable grants and investigator account on every network action."""
    approval = _approval_store().read(case.get("approval_id"))
    if (not approval or not approval["active"]
            or approval["user_id"] != case["owner_id"]
            or approval["target"] != case["target"]
            or approval["task_id"] != case["task_id"]
            or approval["project_id"] != case["project_id"]):
        raise AssessmentInvalid("La autorización administrativa no está vigente para este expediente.")
    assignee = get_user(approval["user_id"])
    if not assignee or not assignee["active"] or assignee["must_change_password"]:
        raise AssessmentInvalid("El investigador no está habilitado.")
    return approval


def _read_bridge(case):
    approval = _mandate(case)
    if "perimeter" not in approval["vectors"]:
        raise AssessmentInvalid("La autorización no permite comprobaciones perimetrales.")
    if case["task_id"] is None:
        raise AssessmentInvalid("El administrador debe vincular una tarea existente de Ñandutest.")
    status = NandutestBridge().request(case["task_id"], "GET")
    if (status.get("approved_domain") != case["target"]
            or status.get("mode") != "passive_https"
            or status.get("task_id") != case["task_id"]):
        raise AssessmentInvalid("La tarea Ñandutest no corresponde al dominio y modo autorizados.")
    return status


@security_exercise_bp.get("/capabilities")
def capabilities():
    if not _uid():
        return _err("Iniciá sesión.", 401)
    return jsonify({"success": True, "data": {
        "modeling": "Getangiru (grafo/memoria cuando esté configurado) + STRIDE",
        "analysis_concurrency": 2,
        "real_network_origins": 1,
        "distributed_network_tests": False,
        "active_exploitation": False,
        "nandutest_bridge_configured": NandutestBridge.configured(),
        "requires_approved_nandutest_task": True,
        "pilot_mode": "passive_https",
        "reports": "markdown_persistente",
        "admin_only_approval": True,
        "researcher_role_supported": True,
        "max_cases_per_investigator": None,
        "repeat_approval_per_case": False,
        "administrator": is_admin(),
    }})


@security_exercise_bp.get("/approvals")
def approvals():
    if not _uid():
        return _err("Iniciá sesión.", 401)
    try:
        offset = int(request.args.get("offset", "0"))
        result = _approval_store().list(None if is_admin() else _uid(), offset=offset)
        return jsonify({"success": True, "data": result})
    except (AssessmentInvalid, ValueError):
        return _err("Página inválida.", 422)


@security_exercise_bp.post("/approvals")
def approve_investigator():
    if not is_admin():
        return _err("Solo el administrador puede autorizar investigadores.", 403)
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or set(body) - {
        "user_id", "target", "task_id", "project_id", "vectors", "reference",
    }:
        return _err("Solicitud de autorización inválida.", 422)
    assignee_id = body.get("user_id")
    assignee = get_user(assignee_id) if isinstance(assignee_id, str) else None
    if not assignee or not assignee["active"] or assignee["role"] not in (
        "researcher", "analyst", "administrator",
    ):
        return _err("Elegí un investigador activo.", 422)
    project_id = body.get("project_id") or None
    if project_id is not None:
        if (not isinstance(project_id, str) or not PROJECT_RE.fullmatch(project_id)
                or project_owner(project_id) != assignee_id):
            return _err("El proyecto debe pertenecer al investigador autorizado.", 422)
    try:
        result = _approval_store().grant(
            user_id=assignee_id, approved_by=_uid(), target=body.get("target"),
            task_id=body.get("task_id") or None, project_id=project_id,
            vectors=body.get("vectors") if "vectors" in body else sorted(VECTORS_ALLOWED),
            reference=body.get("reference", ""),
        )
        return jsonify({"success": True, "data": result}), 201
    except AssessmentInvalid as exc:
        return _err(str(exc), 422)


@security_exercise_bp.post("/approvals/<approval_id>/revoke")
def revoke_approval(approval_id):
    if not is_admin():
        return _err("Solo el administrador puede revocar autorizaciones.", 403)
    record = _approval_store().revoke(approval_id)
    if not record:
        return _err("Autorización no disponible.", 404)
    return jsonify({"success": True, "data": record})


@security_exercise_bp.get("/cases")
def list_cases():
    if not _uid():
        return _err("Iniciá sesión.", 401)
    try:
        offset = int(request.args.get("offset", "0"))
        result = _store().list(None if is_admin() else _uid(), offset=offset)
    except (AssessmentInvalid, ValueError):
        return _err("Página inválida.", 422)
    return jsonify({"success": True, "data": result})


@security_exercise_bp.post("/cases")
def create_case():
    if not _uid():
        return _err("Iniciá sesión.", 401)
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or set(body) - {"approval_id", "objective", "getangiru_consent"}:
        return _err("Para iniciar un ejercicio, seleccioná una autorización administrativa.", 422)
    approval = _approval_store().read(body.get("approval_id"))
    if not approval or not approval["active"] or approval["user_id"] != _uid():
        return _err("No tenés una autorización administrativa vigente para este objetivo.", 403)
    assignee = get_user(_uid())
    if not assignee or not assignee["active"] or assignee["must_change_password"]:
        return _err("Cuenta no habilitada para investigar.", 403)
    try:
        objective = body.get("objective")
        if not isinstance(objective, str) or not 10 <= len(objective.strip()) <= 1200:
            raise AssessmentInvalid("Describí el objetivo en 10 a 1200 caracteres.")
        objective = objective.strip()
        project_id = approval["project_id"]
        if project_id and not can_access_project(project_id):
            return _err("Proyecto no disponible.", 404)
        # Immutable server-side grant scope; no client-supplied target or task ID.
        context = getangiru_context(
            project_id, approval["target"], consent=body.get("getangiru_consent") is True,
        )
        model = threat_model(approval["target"], objective, context=context)
        model["vectors"] = [
            vector for vector in model["vectors"] if vector["id"] in approval["vectors"]
        ]
        model["approval_id"] = approval["id"]
        case = _store().create(
            owner_id=_uid(), project_id=project_id, target=approval["target"],
            objective=objective, task_id=approval["task_id"], ticket=approval["reference_digest"],
            threat=model, approval_id=approval["id"],
        )
        return jsonify({"success": True, "data": case}), 201
    except AssessmentInvalid as exc:
        return _err(str(exc), 422)


@security_exercise_bp.get("/cases/<run_id>")
def read_case(run_id):
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    return jsonify({"success": True, "data": case})


@security_exercise_bp.post("/cases/<run_id>/refresh")
def refresh_case(run_id):
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    try:
        status = _read_bridge(case)
        result = _store().update(run_id, case["owner_id"], state=case["state"], ndt_status=status)
        return jsonify({"success": True, "data": result})
    except AssessmentInvalid as exc:
        return _err(str(exc), 409)
    except BridgeUnavailable:
        return _err("Ñandutest no está disponible para la consulta autorizada.", 503)


@security_exercise_bp.post("/cases/<run_id>/check")
def request_check(run_id):
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    # No extra approval dialogue: the administrator's revocable grant is the
    # Tenonderã mandate. Technical protection remains in the Ñandutest pilot.
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict) or body:
        return _err("Esta comprobación no requiere otra autorización ni parámetros.", 422)
    try:
        status = _read_bridge(case)
        if status.get("approved") is not True:
            return _err("La tarea técnica en Ñandutest no está disponible o su alcance fue revocado.", 409)
        outcome = NandutestBridge().request(case["task_id"], "POST", {"domain": case["target"]})
        if outcome.get("mode") != "passive_https" or outcome.get("task_id") != case["task_id"]:
            raise BridgeUnavailable("Ñandutest devolvió una respuesta incompatible.")
        # Check the administrator mandate again before saving the outcome.
        _mandate(case)
        latest = _read_bridge(case)
        result = _store().update(
            run_id, case["owner_id"], state="comprobacion_pasiva",
            ndt_status=latest, check_result=outcome,
        )
        return jsonify({"success": True, "data": result})
    except AssessmentInvalid as exc:
        return _err(str(exc), 409)
    except BridgeUnavailable:
        return _err("Ñandutest no pudo completar o verificar la comprobación.", 503)


@security_exercise_bp.get("/cases/<run_id>/report")
def export_case(run_id):
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    report = markdown_report(case)
    response = Response(report, mimetype="text/markdown; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="seguridad-{run_id}.md"'
    response.headers["Cache-Control"] = "no-store"
    return response
