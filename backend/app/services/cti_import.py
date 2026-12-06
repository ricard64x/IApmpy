"""Local, non-executing reader for CTI Expert STIX bundle exports."""
from collections import Counter
import re

MAX_BYTES = 512 * 1024
MAX_OBJECTS = 1000
TYPE_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}--[0-9a-fA-F-]{36}$")


def summarize_bundle(bundle):
    """Summarize imported intelligence, never resolve or execute its contents."""
    if not isinstance(bundle, dict) or bundle.get("type") != "bundle":
        raise ValueError("Se requiere un bundle STIX.")
    objects = bundle.get("objects")
    if not isinstance(objects, list) or len(objects) > MAX_OBJECTS:
        raise ValueError("Cantidad de objetos STIX inválida.")
    counts = Counter()
    seen = set()
    for obj in objects:
        if not isinstance(obj, dict):
            raise ValueError("Objeto STIX inválido.")
        kind, identifier = obj.get("type"), obj.get("id")
        if (not isinstance(kind, str) or not TYPE_RE.fullmatch(kind)
                or not isinstance(identifier, str) or not ID_RE.fullmatch(identifier)
                or not identifier.startswith(kind + "--")):
            raise ValueError("Tipo o identificador STIX inválido.")
        if identifier not in seen:
            counts[kind] += 1
            seen.add(identifier)
    return {
        "source_format": "stix_bundle",
        "object_count": len(objects),
        "unique_object_count": len(seen),
        "types": dict(sorted(counts.items())),
        "verified": False,
        "persisted": False,
        "network_access": False,
    }
