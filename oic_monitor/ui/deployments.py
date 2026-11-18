"""Pestana Despliegues. Los despliegues se arman a mano en OIC (uno por proyecto, mismo codigo): aca se buscan los
proyectos que lo tienen, se sube cada integracion a su ultima version activa y se descargan los .car."""
import io
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import pandas as pd
import streamlit as st

from ..deployments import CODE_RE, DEP_DEFAULT, changes, resolve_versions
from ..errors import OicError
from ..inventory import first
from ..storage import downloads_dir, now_str, record_run
from .history import history_view
from .migration import migration_view

ss = st.session_state
VISTAS = ["Descargar despliegues", "Pasar a otro ambiente", "Historial"]


def project_list(client):
    """Proyectos: los del inventario cargado o, si no hay, consultados a OIC (cacheados en la sesion)."""
    if ss.get("result"):
        return ss.result["projects"]
    if "dep_projects" not in ss:
        ss.dep_projects = [{"id": first(p, "id", "code", "name"), "name": first(p, "name", "displayName", "id")}
                           for p in client.projects()]
    return ss.dep_projects


# ---------- busqueda
def scan_one(client, pid, code):
    dep = client.deployment(pid, code)
    return (dep, client.project_integrations(pid)) if dep is not None else None


def scan_deployments(client, code, projects):
    """Busca el despliegue `code` en todos los proyectos y resuelve las versiones a usar en cada uno."""
    found, errors = {}, []
    bar = st.progress(0.0, text=f"Buscando {code} en {len(projects)} proyectos...")
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(scan_one, client, p["id"], code): p["id"] for p in projects}
        for n, f in enumerate(as_completed(futs), 1):
            pid = futs[f]
            try:
                res = f.result()
            except OicError as e:
                errors.append(f"{pid}: {e}")
                res = None
            if res:
                dep, ints = res
                found[pid] = {"nombre": dep.get("name") or code, "descripcion": dep.get("description") or "",
                              "filas": resolve_versions(dep, ints)}
            bar.progress(n / len(futs), text=f"{n}/{len(futs)} proyectos · {len(found)} con {code}")
    bar.empty()
    ss.dl_scan = {"codigo": code, "instancia": client.instance, "fecha": now_str(),
                  "revisados": len(projects), "found": dict(sorted(found.items())), "errors": errors}


# ---------- descarga
def download(client, code, pids, do_update, names):
    """Por proyecto: si corresponde, actualiza las versiones del despliegue; luego exporta el .car filtrado por el
    despliegue. Queda registrado en el historial (con el estado previo, para poder deshacer)."""
    scan = ss.dl_scan
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = downloads_dir(client.instance) / f"{code}_{ts}"
    run = {"id": f"{ts}_{code}", "fecha": now_str(), "instancia": client.instance, "codigo": code,
           "nombre": code, "descripcion": "", "perfil": "", "tipo": "descarga", "proyectos": []}
    cars = {}
    bar = st.progress(0.0, text="Descargando despliegues...")
    for n, pid in enumerate(pids, 1):
        info = scan["found"][pid]
        ints = [{"code": f["code"], "version": f["version"]} for f in info["filas"]]
        cambios = changes(info["filas"])
        r = {"proyecto": pid, "integraciones": ints, "accion": "", "anterior": None, "archivo": "",
             "cambios": len(cambios), "error": "", "deshecho": False}
        try:
            if do_update and cambios:
                bar.progress((n - 0.7) / len(pids), text=f"{pid}: actualizando versiones de {code}...")
                res = client.save_deployment(pid, code, info["nombre"], ints, info["descripcion"])
                r["accion"], r["anterior"] = res["accion"], res["anterior"]
                for f in info["filas"]:  # el despliegue en OIC ya quedo con estas versiones
                    f["actual"] = f["version"]
            bar.progress((n - 0.4) / len(pids), text=f"{pid}: exportando .car...")
            fname, data = client.export_deployment(pid, code, names.get(pid))
            cars[fname] = data
            folder.mkdir(parents=True, exist_ok=True)
            (folder / fname).write_bytes(data)
            r["archivo"] = f"{fname} ({len(data) / 1024:.0f} KB)"
        except Exception as e:  # un proyecto con error no detiene el resto
            r["error"] = str(e)
        run["proyectos"].append(r)
        bar.progress(n / len(pids), text=f"{n}/{len(pids)} proyectos")
    bar.empty()
    record_run(run)
    zbytes = None
    if cars:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for fname, data in cars.items():
                z.writestr(fname, data)
        zbytes = buf.getvalue()
    ss.dep_last = {"run": run, "zip": zbytes, "zipname": f"despliegue_{code}_{ts}.zip",
                   "folder": str(folder) if cars else ""}


def show_last_result():
    last = ss.get("dep_last")
    if not last:
        return
    run = last["run"]
    st.markdown(f"#### Resultado · {run['codigo']} · {run['fecha']}")
    df = pd.DataFrame([{"Proyecto": r["proyecto"], "Integraciones": len(r["integraciones"]),
                        "Versiones": f"{r['cambios']} actualizadas" if r["accion"] else
                        (f"{r['cambios']} sin actualizar" if r.get("cambios") else "sin cambios"),
                        "Archivo": r["archivo"] or "-", "Error": r["error"]}
                       for r in run["proyectos"]])
    st.dataframe(df, hide_index=True, use_container_width=True,
                 column_config={"Error": st.column_config.TextColumn(width="large")})
    errores = int((df["Error"] != "").sum())
    msg = f"{len(df) - errores} proyectos descargados" + (f", {errores} con error" if errores else "")
    (st.warning if errores else st.success)(msg)
    if last["zip"]:
        st.download_button("Descargar todos los .car (ZIP)", last["zip"], last["zipname"], "application/zip",
                           type="primary", key=f"dl_{run['id']}")
        st.caption(f"Tambien guardados en {last['folder']}")


# ---------- vista: descargar
def download_view(client, projects, names):
    c = st.columns([3, 1], vertical_alignment="bottom")
    code = c[0].text_input("Codigo del despliegue", DEP_DEFAULT, key="dl_code").strip().upper()
    if code and not CODE_RE.match(code):
        st.error("El codigo solo puede tener letras, numeros y _ (maximo 50).")
        return
    if c[1].button("Buscar en proyectos", type="primary", disabled=not code, use_container_width=True):
        scan_deployments(client, code, projects)
        ss.pop("dep_last", None)

    scan = ss.get("dl_scan")
    if not scan or scan["codigo"] != code or scan["instancia"] != client.instance:
        st.info(f"Pulsa **Buscar en proyectos** para encontrar los proyectos que tienen el despliegue `{code}` "
                f"({len(projects)} proyectos en la instancia).")
        return

    found = scan["found"]
    st.caption(f"Busqueda del {scan['fecha']}")
    if scan["errors"]:
        with st.expander(f"{len(scan['errors'])} proyectos con error al consultar"):
            st.code("\n".join(scan["errors"]))
    if not found:
        st.warning(f"Ningun proyecto tiene el despliegue `{code}`.")
        return

    m = st.columns(4)
    m[0].metric("Proyectos revisados", scan["revisados"])
    m[1].metric(f"Con {code}", len(found))
    m[2].metric("Integraciones", sum(len(v["filas"]) for v in found.values()))
    m[3].metric("Con version a actualizar", sum(len(changes(v["filas"])) for v in found.values()))

    st.dataframe(pd.DataFrame([{"Proyecto": pid, "Nombre": names.get(pid, pid), "Integraciones": len(v["filas"]),
                                "A actualizar": len(changes(v["filas"])), "Descripcion": v["descripcion"]}
                               for pid, v in found.items()]),
                 hide_index=True, use_container_width=True,
                 column_config={"Descripcion": st.column_config.TextColumn(width="large")})

    st.markdown("##### Integraciones por proyecto")
    st.caption("Se mantienen las integraciones del despliegue; de cada una se usa la ultima version activa "
               "o, si no hay ninguna activa, la ultima version.")
    for pid, v in found.items():
        cam = len(changes(v["filas"]))
        with st.expander(f"**{pid}** · {len(v['filas'])} integraciones" + (f" · {cam} a actualizar" if cam else "")):
            st.dataframe(pd.DataFrame([{"Codigo": f["code"], "En el despliegue": f["actual"],
                                        "A descargar": f["version"], "Estado": f["estado"],
                                        "Criterio": f["criterio"],
                                        "Cambio": "si" if f["version"] != f["actual"] else ""}
                                       for f in v["filas"]]),
                         hide_index=True, use_container_width=True)
            faltan = [f["code"] for f in v["filas"] if f["criterio"].startswith("no existe")]
            if faltan:
                st.warning("No existen en el proyecto (se dejan como estan): " + ", ".join(faltan))

    st.divider()
    pids = st.multiselect("Proyectos a descargar", list(found), default=list(found), key=f"dl_sel_{scan['fecha']}")
    cam = sum(len(changes(found[p]["filas"])) for p in pids)
    do_update, ok = False, True
    if cam:
        do_update = st.checkbox(f"Actualizar {cam} versiones en los despliegues `{code}` de OIC antes de descargar",
                                True, key="dl_update",
                                help="Sin esto, el .car sale con las versiones tal como estan en el despliegue.")
        if do_update:
            ok = st.checkbox(f"Confirmo que se modificaran despliegues `{code}` en la instancia "
                             f"**{client.instance}** (se puede deshacer desde Historial)", key="dl_confirm")
    if st.button(f"Descargar {len(pids)} despliegues", type="primary", disabled=not (pids and ok)):
        download(client, code, pids, do_update, names)
    show_last_result()


def deployments_tab(client):
    st.subheader("Despliegues")
    try:
        projects = project_list(client)
    except OicError as e:
        st.error(str(e))
        return
    names = {p["id"]: p.get("name") or p["id"] for p in projects}
    vista = st.radio("Vista", VISTAS, key="dep_view", horizontal=True, label_visibility="collapsed")
    if vista == VISTAS[0]:
        st.caption("Busca los proyectos que tienen el despliegue (armado a mano en OIC), deja cada integracion en su "
                   "ultima version activa y descarga el .car de cada proyecto.")
        try:
            download_view(client, projects, names)
        except OicError as e:
            st.error(str(e))
    elif vista == VISTAS[1]:
        migration_view(client, ss.cfg)
    else:
        history_view(client)
