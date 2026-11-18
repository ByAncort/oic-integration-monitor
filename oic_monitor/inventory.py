"""Normalizacion de las integraciones que devuelve OIC a filas planas del inventario."""

SIN_PROYECTO = "(sin proyecto)"  # integraciones que no pertenecen a ningun proyecto


def key_of(pid, iid):
    """Clave de una integracion en los dicts de detalle y payloads."""
    return f"{pid}||{iid}"


def first(d, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return ""


def compact(obj):
    """Quita los 'links' (HATEOAS) de la respuesta para guardar solo el contenido util."""
    if isinstance(obj, dict):
        return {k: compact(v) for k, v in obj.items() if k != "links"}
    if isinstance(obj, list):
        return [compact(v) for v in obj]
    return obj


def _names(items, key="name"):
    return "; ".join(str(first(x, key, "id", "code")) for x in items or [] if isinstance(x, dict))


def endpoints(i, role):
    """Endpoints (actions) del flujo por rol: SOURCE = trigger, TARGET = invoke."""
    return [f"{e.get('name', '')} [{(e.get('connection') or {}).get('id', '')}]"
            for e in i.get("endPoints") or [] if e.get("role") == role]


def to_row(project, i, project_name=""):
    deps = i.get("dependencies") or {}
    conns = deps.get("connections") or []
    return {
        "proyecto": project,
        "proyecto_nombre": project_name,
        "codigo": i.get("code", ""),
        "version": i.get("version", ""),
        "nombre": first(i, "name", "displayName", "code"),
        "descripcion": str(first(i, "description", "desc")).strip(),
        "estado": i.get("status", ""),
        "activacion": i.get("activationStatus", ""),
        "patron": first(i, "patternDescription", "pattern"),
        "estilo": first(i, "styleDescription", "style"),
        "alcance": i.get("scope", ""),
        "trigger": "; ".join(endpoints(i, "SOURCE")),
        "invokes": "; ".join(endpoints(i, "TARGET")),
        "conexiones": "; ".join(f"{c.get('id', '')} ({c.get('type', '')}, {c.get('role', '')})".replace(" (, )", "")
                                for c in conns),
        "lookups": _names(deps.get("lookups")),
        "librerias": _names(deps.get("libraries")),
        "certificados": _names(deps.get("certificates")),
        "programada": i.get("scheduleDefinedFlag", ""),
        "tracking": _names([v for v in i.get("trackingVariables") or [] if v.get("xpath")]),  # solo las configuradas
        "trazas": i.get("tracingEnabledFlag", ""),
        "trazas_payload": i.get("payloadTracingEnabledFlag", ""),
        "endpoint_uri": i.get("endPointURI", ""),
        "smart_tags": i.get("smartTags", ""),
        "keywords": i.get("keywords", ""),
        "completitud": i.get("percentageComplete", ""),
        "bloqueada": i.get("lockedFlag", ""),
        "creado": i.get("created", ""),
        "creado_por": i.get("createdBy", ""),
        "ultima_modificacion": i.get("lastUpdated", ""),
        "modificado_por": i.get("lastUpdatedBy", ""),
        "id": i.get("id", ""),
    }
