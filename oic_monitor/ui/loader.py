"""Carga del inventario desde OIC con barra de progreso."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import streamlit as st

from ..errors import OicError
from ..inventory import SIN_PROYECTO, compact, first, key_of, to_row
from ..payloads import extract_payloads
from ..storage import save_snapshot


def run_load(client, include_global, with_detail, with_payloads):
    bar = st.progress(0.0, text="Obteniendo token OAuth...")
    client.token.get()
    bar.progress(0.0, text="Obteniendo proyectos...")
    projects = [{"id": first(p, "id", "code", "name"), "name": first(p, "name", "displayName", "id"),
                 "description": first(p, "description", "desc")} for p in client.projects()]

    found, errors = [], []
    for n, p in enumerate(projects, 1):
        bar.progress(n / max(len(projects), 1), text=f"Proyecto {n}/{len(projects)}: {p['id']}")
        try:
            found += [(p["id"], i) for i in client.project_integrations(p["id"])]
        except OicError as e:  # un proyecto con error no detiene el resto
            errors.append(f"{p['id']}: {e}")

    if include_global:
        bar.progress(1.0, text="Integraciones fuera de proyectos...")
        found += [(SIN_PROYECTO, i) for i in client.global_integrations()]

    details = {}
    if with_detail:  # GET /projects/{p}/integrations/{id}: endpoints, conexiones, lookups, tracking...
        pending = [k for k, (_, i) in enumerate(found) if i.get("id")]
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(client.integration_detail, None if found[k][0] == SIN_PROYECTO else found[k][0],
                              found[k][1]["id"]): k for k in pending}
            for n, f in enumerate(as_completed(futs), 1):
                k = futs[f]
                pid, i = found[k]
                try:
                    d = compact(f.result())
                    found[k] = (pid, {**i, **d})
                    details[key_of(pid, i["id"])] = d
                except OicError as e:
                    errors.append(f"{i.get('id')}: {e}")
                bar.progress(n / len(pending), text=f"Detalle {n}/{len(pending)}: {i.get('code', '')}")

    names = {p["id"]: p["name"] for p in projects}
    result = {"instance": client.instance, "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
              "projects": projects, "rows": [to_row(pid, i, names.get(pid, pid)) for pid, i in found],
              "details": details, "errors": errors}
    if with_payloads:
        load_payloads(client, result, bar)
    save_snapshot(result)
    bar.empty()
    return result


def load_payloads(client, result, bar):
    """Exporta cada proyecto (.car) y extrae de los .jca los payloads de ejemplo de cada trigger/invoke."""
    pids = [p["id"] for p in result["projects"]]
    payloads, errors = {}, []
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(client.export_project, pid): pid for pid in pids}
        for n, f in enumerate(as_completed(futs), 1):
            pid = futs[f]
            try:
                for iid, acts in extract_payloads(f.result()).items():
                    payloads[key_of(pid, iid)] = acts
            except Exception as e:  # un proyecto que no exporta no detiene el resto
                errors.append(f"Export {pid}: {e}")
            bar.progress(n / max(len(pids), 1), text=f"Exportando proyecto {n}/{len(pids)}: {pid}")
    result["payloads"] = payloads
    result["errors"] = [e for e in result.get("errors", []) if not e.startswith("Export ")] + errors


def add_payloads(client, result):
    """Agrega (o actualiza) los payloads al resultado actual sin volver a cargar todo."""
    bar = st.progress(0.0, text="Exportando proyectos...")
    load_payloads(client, result, bar)
    save_snapshot(result)
    bar.empty()
