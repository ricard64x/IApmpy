"""Authenticated administrator-only Cloudflare static source-audit chat."""
from __future__ import annotations

import threading

from flask import Blueprint, g, jsonify, request

from ..auth import is_admin
from ..config import Config
from ..services.cloudflare_security_audit import (
    UPSTREAM_SHA, MAX_PROMPT_CHARS, MAX_SOURCE_CHARS,
    skill_available, provider_is_external, validated_request, build_messages,
)
from ..utils.llm_client import LLMClient

security_audit_bp = Blueprint("security_audit", __name__)
AUDIT_CAPACITY = threading.BoundedSemaphore(value=1)


def denied():
    return jsonify({"success": False, "error": "Solo administradores pueden usar la auditoría de código."}), 403


@security_audit_bp.route("/capabilities", methods=["GET"])
def capabilities():
    if not is_admin():
        return denied()
    return jsonify({"success": True, "data": {
        "name": "Cloudflare security-audit",
        "source": "https://github.com/cloudflare/security-audit-skill",
        "source_commit": UPSTREAM_SHA,
        "installed": skill_available(),
        "mode": "orientativo_lectura_estatica",
        "external_model": provider_is_external(Config.LLM_BASE_URL),
        "max_prompt_chars": MAX_PROMPT_CHARS,
        "max_source_chars": MAX_SOURCE_CHARS,
        "active_scans": False,
        "independent_verification": False,
        "results_persisted": False,
    }})


@security_audit_bp.route("/chat", methods=["POST"])
def audit_chat():
    if not is_admin():
        return denied()
    try:
        prompt, source = validated_request(request.get_json(silent=True))
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 422
    if not skill_available():
        return jsonify({"success": False, "error": "Metodología Cloudflare no disponible."}), 503
    if not source:
        return jsonify({"success": True, "data": {
            "answer": "Para revisar vulnerabilidades necesito el código fuente. Pegá un fragmento en el área de código y volvé a enviar tu solicitud. Una URL no autoriza escaneos ni permite confirmar hallazgos.",
            "mode": "orientativo_sin_codigo",
            "findings_verified": False,
            "source_commit": UPSTREAM_SHA,
        }})
    if not AUDIT_CAPACITY.acquire(blocking=False):
        return jsonify({"success": False, "error": "Hay otra revisión en curso. Volvé a intentarlo cuando termine."}), 429
    try:
        messages = build_messages(prompt, source)
        llm = LLMClient()
        answer = llm.chat(messages=messages, temperature=0.1, max_tokens=1400)
        if not isinstance(answer, str) or not answer.strip():
            raise RuntimeError("El modelo no devolvió contenido útil.")
        return jsonify({"success": True, "data": {
            "answer": answer.strip()[:16000],
            "mode": "revision_estatica_asistida",
            "findings_verified": False,
            "source_commit": UPSTREAM_SHA,
        }})
    except Exception:
        # Never echo provider details, API tokens, prompts or source code in errors.
        return jsonify({"success": False, "error": "El modelo de auditoría no respondió. Revisá la configuración o capacidad del motor."}), 503
    finally:
        AUDIT_CAPACITY.release()
