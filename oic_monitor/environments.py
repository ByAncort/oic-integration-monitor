"""Ambientes OIC (DEV, IST, QA...) y comparacion de sus integraciones activas. Los ambientes con sus credenciales se
guardan en el navegador de cada usuario (ui/browser_store.py), no en el servidor."""
from concurrent.futures import ThreadPoolExecutor, as_completed

from .deployments import vkey
from .errors import OicError
from .inventory import SIN_PROYECTO, first

IGUAL = "Igual"
A_MAYOR = "Mas nueva en A"
B_MAYOR = "Mas nueva en B"
OTRAS = "Misma ultima, otras activas distintas"
SOLO_A = "Solo activa en A"
SOLO_B = "Solo activa en B"
RESULTADOS = [A_MAYOR, B_MAYOR, OTRAS, SOLO_A, SOLO_B, IGUAL]


def same_instance(a, b) -> bool:
    return (a.get("base_url", "").rstrip("/"), a.get("instance")) == (b.get("base_url", "").rstrip("/"), b.get("instance"))


def read_environment(client, include_global=True, progress=None) -> dict:
    """Lee (solo lectura) todas las versiones de las integraciones de una instancia.
    Devuelve {"projects": n, "ints": {(proyecto, codigo): [integracion, ...]}, "errors": {proyecto: mensaje}}.
    Un proyecto con error no detiene el resto; si falla la lista de proyectos (credenciales, instancia) se lanza."""
    pids = [first(p, "id", "code", "name") for p in client.projects()]
    ints, errors = {}, {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(client.project_integrations, pid): pid for pid in pids}
        if include_global:
            futs[ex.submit(client.global_integrations)] = SIN_PROYECTO
        for n, f in enumerate(as_completed(futs), 1):
            pid = futs[f]
            try:
                for i in f.result():
                    ints.setdefault((pid, i.get("code", "")), []).append(i)
            except OicError as e:
                errors[pid] = str(e)
            if progress:
                progress(n / len(futs), f"{n}/{len(futs)} proyectos")
    return {"projects": len(pids), "ints": ints, "errors": errors}


def _side(versions):
    """Resumen de una integracion en un ambiente: versiones activas (de mayor a menor) y texto a mostrar."""
    act = sorted((i for i in versions if i.get("status") == "ACTIVATED"),
                 key=lambda i: vkey(i.get("version")), reverse=True)
    if act:
        text = ", ".join(i.get("version", "") for i in act)
    elif versions:
        last = max(versions, key=lambda i: vkey(i.get("version")))
        text = f"Sin activa (ultima {last.get('version', '')})"
    else:
        text = "No existe"
    return [i.get("version", "") for i in act], text, act[0].get("lastUpdated", "") if act else ""


def _result(a, b):
    if not b:
        return SOLO_A
    if not a:
        return SOLO_B
    if a == b:
        return IGUAL
    if vkey(a[0]) == vkey(b[0]):
        return OTRAS
    return A_MAYOR if vkey(a[0]) > vkey(b[0]) else B_MAYOR


def compare_active(env_a, env_b) -> list:
    """Una fila por integracion (proyecto + codigo) activa en al menos uno de los ambientes. Puede haber varias
    versiones activas a la vez (01.x y 02.x): es Igual solo si coinciden todas.
    Los proyectos que no se pudieron leer en un ambiente se excluyen: parecerian faltantes sin serlo."""
    skip = set(env_a["errors"]) | set(env_b["errors"])
    rows = []
    for key in sorted(set(env_a["ints"]) | set(env_b["ints"])):
        if key[0] in skip:
            continue
        ia, ib = env_a["ints"].get(key, []), env_b["ints"].get(key, [])
        (va, ta, ma), (vb, tb, mb) = _side(ia), _side(ib)
        if not va and not vb:
            continue
        rows.append({"proyecto": key[0], "codigo": key[1], "nombre": first((ia or ib)[0], "name", "code"),
                     "resultado": _result(va, vb), "version_a": ta, "version_b": tb,
                     "modificado_a": ma, "modificado_b": mb})
    return rows
