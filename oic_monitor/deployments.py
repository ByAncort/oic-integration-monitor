"""Despliegues armados a mano en OIC: de cada integracion del despliegue (sin cambiar cuales son) se usa la
ultima version ACTIVATED del proyecto o, si ninguna esta activa, la ultima version."""
import re

DEP_DEFAULT = "ENTELONE_DEV1_IST_P2P_V1"
CODE_RE = re.compile(r"^[A-Z0-9_]{1,50}$")


def vkey(v):
    """'01.00.0003' -> (1, 0, 3), para comparar versiones numericamente."""
    return tuple(int(x) for x in re.findall(r"\d+", str(v or "")))


def resolve_versions(dep, ints):
    """dep: despliegue de OIC (con sus integraciones); ints: integraciones del proyecto (todas sus versiones).
    Devuelve una fila por integracion: code, actual (version en el despliegue), version (a usar), estado, criterio."""
    by_code = {}
    for i in ints:
        by_code.setdefault(i.get("code"), []).append(i)
    rows, seen = [], set()
    for it in dep.get("integrations") or []:
        code, cur = it.get("code"), it.get("version")
        if code in seen:  # el mismo codigo dos veces: queda una sola version
            continue
        seen.add(code)
        vs = by_code.get(code) or []
        act = [i for i in vs if i.get("status") == "ACTIVATED"]
        best = max(act or vs, key=lambda i: vkey(i.get("version"))) if vs else None
        rows.append({"code": code, "actual": cur, "version": best.get("version") if best else cur,
                     "estado": best.get("status", "") if best else "",
                     "criterio": "ultima activa" if act else "ultima (sin activas)" if vs else "no existe en el proyecto"})
    return rows


def changes(filas):
    """Filas cuya version a usar es distinta de la que tiene el despliegue."""
    return [f for f in filas if f["version"] != f["actual"]]
