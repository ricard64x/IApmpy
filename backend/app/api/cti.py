"""Administrator-only defensive CTI import preview."""
import json
from flask import Blueprint, jsonify, request
from ..auth import is_admin, current_user
from ..services.cti_import import MAX_BYTES, summarize_bundle

cti_bp = Blueprint("cti", __name__)


@cti_bp.route("/capabilities", methods=["GET"])
def capabilities():
    if not is_admin() or not current_user():
        return jsonify(success=False, error="Acceso restringido."), 403
    return jsonify(success=True, data={
        "name": "CTI Expert - importación STIX",
        "source": "https://github.com/7onez/cti-expert",
        "mode": "local_import_preview",
        "upstream_engine_installed": False,
        "active_scans": False,
        "max_bytes": MAX_BYTES,
    })


@cti_bp.route("/preview", methods=["POST"])
def preview():
    if not is_admin() or not current_user():
        return jsonify(success=False, error="Acceso restringido."), 403
    if request.mimetype != "application/json":
        return jsonify(success=False, error="Se requiere JSON."), 415
    if request.content_length is None or request.content_length > MAX_BYTES:
        return jsonify(success=False, error="Tamaño de entrada no permitido."), 413
    try:
        raw = request.stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return jsonify(success=False, error="Entrada demasiado grande."), 413
        data = summarize_bundle(json.loads(raw))
    except (ValueError, RecursionError):
        return jsonify(success=False, error="Bundle STIX inválido."), 422
    return jsonify(success=True, data=data)
