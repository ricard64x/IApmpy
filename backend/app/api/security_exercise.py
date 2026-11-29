"""Administrator-authorized security exercise workflow from Tenonderã chat.

A prompt starts local Getangiru/STRIDE modeling. It cannot independently
authorize an active pentest or start network probes. An attached task in
Ñandutest must already have a domain-exact live passive pilot approval.
"""
from __future__ import annotations

import re
from flask import Blueprint, Response, jsonify, request

from ..auth import is_admin, current_user, can_access_project
from ..config import Config
from ..services.security_exercise import (
    AssessmentInvalid, BridgeUnavailable, NandutestBridge,
    SecurityExerciseStore, getangiru_context, markdown_report,
    threat_model, valid_domain, RUN_RE, PROJECT_RE,
)

security_exercise_bp = Blueprint("security_exercise", __name__)
TICKET_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9 _./:#-]{7,127}$")


def _err(message, status):
    return jsonify({"success": False, "error": message}), status


def _admin():
    return is_admin() and bool(current_user())


def _store():
    return SecurityExerciseStore(Config.UPLOAD_FOLDER)


def _get(run_id):
    if not _admin():
        return None
    return _store().read(run_id, current_user()["id"])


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
    if not _admin():
        return _err("Acceso reservado al administrador.", 403)
    return jsonify({"success": True, "data": {
        "modeling": "Getangiru (grafo/memoria cuando esté configurado) + STRIDE",
        "analysis_concurrency": 2, "real_network_origins": 1,
        "distributed_network_tests": False,
        "active_exploitation": False,
        "nandutest_bridge_configured": NandutestBridge.configured(),
        "requires_approved_nandutest_task": True,
        "pilot_mode": "passive_https",
        "reports": "markdown_persistente",
    }})


@security_exercise_bp.get("/cases")
def list_cases():
    if not _admin():
        return _err("Acceso reservado al administrador.", 403)
    return jsonify({"success": True, "data": _store().list(current_user()["id"])})


@security_exercise_bp.post("/cases")
def create_case():
    if not _admin():
        return _err("Acceso reservado al administrador.", 403)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _err("Se necesita un objeto JSON.", 422)
    if set(body) - {"target", "objective", "project_id", "task_id", "approval_ticket", "confirmed_scope", "getangiru_consent"}:
        return _err("La solicitud incluye campos no reconocidos.", 422)
    if body.get("confirmed_scope") is not True:
        return _err("Confirmá que el objetivo está autorizado en tu inventario.", 422)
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
            if not can_access_project(project_id):
                return _err("Proyecto no disponible para este usuario.", 404)
        task_id = body.get("task_id") or None
        if task_id is not None and (type(task_id) is not int or not 1 <= task_id <= 2_000_000_000):
            raise AssessmentInvalid("ID de tarea Ñandutest inválido.")
        ticket = body.get("approval_ticket", "")
        if not isinstance(ticket, str) or (task_id is not None and not TICKET_RE.fullmatch(ticket.strip())):
            raise AssessmentInvalid("Referencia de aprobación: 8 a 128 caracteres (ASCII, espacios y . _ / : # -).")
        context = getangiru_context(project_id, target, consent=body.get("getangiru_consent") is True)
        model = threat_model(target, objective, context=context)
        case = _store().create(
            owner_id=current_user()["id"], project_id=project_id, target=target,
            objective=objective, task_id=task_id, ticket=ticket.strip(), threat=model,
        )
        return jsonify({"success": True, "data": case}), 201
    except AssessmentInvalid as exc:
        return _err(str(exc), 422)


@security_exercise_bp.get("/cases/<run_id>")
def read_case(run_id):
    if not _admin():
        return _err("Acceso reservado al administrador.", 403)
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    return jsonify({"success": True, "data": case})


@security_exercise_bp.post("/cases/<run_id>/refresh")
def refresh_case(run_id):
    if not _admin():
        return _err("Acceso reservado al administrador.", 403)
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    try:
        status = _read_bridge(case)
        updated = _store().update(run_id, current_user()["id"], state=case["state"], ndt_status=status)
        return jsonify({"success": True, "data": updated})
    except AssessmentInvalid as exc:
        return _err(str(exc), 409)
    except BridgeUnavailable:
        return _err("La conexión autenticada con Ñandutest no está disponible.", 503)


@security_exercise_bp.post("/cases/<run_id>/check")
def request_check(run_id):
    if not _admin():
        return _err("Acceso reservado al administrador.", 403)
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict) or body.get("confirm_passive_check") is not True:
        return _err("Confirmá la comprobación pasiva autorizada del dominio exacto.", 422)
    try:
        # Verify current permission on Ñandutest *before* any network check.
        status = _read_bridge(case)
        if status.get("approved") is not True:
            return _err("El piloto de Ñandutest requiere autorización vigente del administrador.", 409)
        outcome = NandutestBridge().request(case["task_id"], "POST", {"domain": case["target"]})
        if outcome.get("mode") != "passive_https" or outcome.get("task_id") != case["task_id"]:
            raise BridgeUnavailable("Ñandutest devolvió una evidencia incompatible.")
        latest = _read_bridge(case)
        updated = _store().update(run_id, current_user()["id"], state="comprobacion_pasiva",
                                  ndt_status=latest, check_result=outcome)
        return jsonify({"success": True, "data": updated})
    except AssessmentInvalid as exc:
        return _err(str(exc), 409)
    except BridgeUnavailable:
        return _err("No se pudo realizar o verificar la comprobación en Ñandutest.", 503)


@security_exercise_bp.get("/cases/<run_id>/report")
def export_case(run_id):
    if not _admin():
        return _err("Acceso reservado al administrador.", 403)
    case = _get(run_id)
    if not case:
        return _err("Expediente no disponible.", 404)
    report = markdown_report(case)
    response = Response(report, mimetype="text/markdown; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="seguridad-{run_id}.md"'
    response.headers["Cache-Control"] = "no-store"
    return response
