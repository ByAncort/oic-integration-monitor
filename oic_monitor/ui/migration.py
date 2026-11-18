"""Vista Pasar a otro ambiente: importa los .car descargados en otra instancia OIC y activa sus integraciones."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pandas as pd
import streamlit as st

from ..client import OicClient
from ..config import config_missing
from ..environments import same_instance
from ..errors import OicError
from ..migration import cars_from_folder, cars_from_upload, integrations_of, read_car
from ..storage import downloads_dir, now_str, record_run
from .browser_store import delete_env, load_envs, save_env
from .setup import CAMPOS

ss = st.session_state
NUEVO = "+ Nuevo ambiente"
ORIGENES = ["Una descarga anterior", "Subir archivos (.car o .zip)"]


# ---------- ambientes destino
def env_editor(origin_cfg):
    """Alta / edicion de un ambiente destino. Los campos parten de la conexion actual para cambiar solo lo necesario."""
    envs = load_envs()
    name = st.text_input("Nombre del ambiente", key="env_name", placeholder="Ej.: IST").strip()
    base = envs.get(name) or origin_cfg
    c = st.columns(2)
    form = {}
    for n, (k, (label, ayuda, secreto)) in enumerate(CAMPOS.items()):
        form[k] = c[n % 2].text_input(label, base.get(k, ""), key=f"env_{k}_{name}", placeholder=ayuda,
                                      type="password" if secreto else "default").strip()
    faltan = config_missing(form)
    if faltan:
        st.caption("Faltan: " + ", ".join(CAMPOS[k][0] for k in faltan))
    if same_instance(form, origin_cfg):
        st.warning("La instancia es la misma del origen: cambia la URL de diseno o la instancia.")
    b = st.columns([1, 1, 3])
    if b[0].button("Probar conexion", key="env_test", disabled=bool(faltan), use_container_width=True):
        with st.spinner("Probando token y API..."):
            try:
                st.success(f"Conexion correcta: {OicClient.from_config(form).ping()} proyectos visibles.")
            except Exception as e:
                st.error(str(e))
    if b[1].button("Guardar ambiente", key="env_save", type="primary", use_container_width=True,
                   disabled=not name or bool(faltan) or same_instance(form, origin_cfg)):
        save_env(name, form)
        ss.mig_env_next = name  # el selector ya se dibujo: se aplica en la proxima ejecucion
        st.rerun()


def pick_env(origin_cfg):
    """Selector del ambiente destino; devuelve (nombre, config) o (None, None)."""
    envs = load_envs()
    opts = sorted(envs) + [NUEVO]
    if "mig_env_next" in ss:
        ss.mig_env = ss.pop("mig_env_next")
    if ss.get("mig_env") not in opts:
        ss.mig_env = opts[0]
    c = st.columns([3, 1], vertical_alignment="bottom")
    name = c[0].selectbox("Ambiente destino", opts, key="mig_env",
                          format_func=lambda n: n if n == NUEVO else f"{n}  ·  {envs[n]['instance']}")
    if name == NUEVO:
        with st.container(border=True):
            st.caption("Los ambientes se guardan en este navegador (cookie), no en el servidor.")
            env_editor(origin_cfg)
        return None, None
    with c[1].popover("Eliminar ambiente", use_container_width=True):
        st.write(f"¿Eliminar el ambiente **{name}** de la app? (No toca nada en OIC)")
        if st.button("Si, eliminar", key="env_del", type="primary"):
            delete_env(name)  # en la proxima ejecucion el selector vuelve al primer ambiente
            st.rerun()
    cfg = envs[name]
    st.caption(f"Destino: **{cfg['instance']}** · `{cfg['base_url'].replace('https://', '')}`")
    return name, cfg


# ---------- archivos a pasar
def download_folders(instance):
    root = downloads_dir(instance)
    if not root.exists():
        return []
    return sorted((p for p in root.iterdir() if p.is_dir() and any(p.glob("*.car"))),
                  key=lambda p: p.stat().st_mtime, reverse=True)


def pick_cars(instance):
    """Devuelve (etiqueta del origen, [car leido]) segun lo elegido; [] si todavia no hay archivos.
    Las descargas anteriores son las de la instancia de origen (la conectada)."""
    origen = st.radio("Archivos a pasar", ORIGENES, key="mig_origen", horizontal=True)
    if origen == ORIGENES[0]:
        folders = download_folders(instance)
        if not folders:
            st.info("No hay descargas guardadas. Descarga los despliegues primero o sube los archivos.")
            return "", []
        folder = st.selectbox("Descarga", folders, key="mig_folder",
                              format_func=lambda p: f"{p.name}  ·  {len(list(p.glob('*.car')))} archivos")
        label, files = folder.name, cars_from_folder(folder)
    else:
        ups = st.file_uploader("Archivos", type=["car", "zip"], accept_multiple_files=True, key="mig_upload")
        if not ups:
            return "", []
        label, files = "archivos subidos", [c for u in ups for c in cars_from_upload(u.name, u.getvalue())]
    cars, errs = [], []
    for fname, data in files:
        try:
            cars.append({**read_car(data, fname), "data": data})
        except Exception as e:
            errs.append(str(e))
    for e in errs:
        st.warning(e)
    return label, cars


# ---------- revision del destino (solo lectura)
def check_one(dst, car):
    if dst.project(car["proyecto"]) is None:
        return {"existe": False, "sin_configurar": []}
    conns = dst.project_connections(car["proyecto"])
    return {"existe": True, "sin_configurar": [c.get("id") for c in conns if c.get("status") != "CONFIGURED"]}


def check_target(dst, cars):
    dst.ping()  # instancia o credenciales malas: OIC responde 404 a todo y los proyectos parecerian "nuevos"
    out = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {car["proyecto"]: ex.submit(check_one, dst, car) for car in cars}
        for pid, f in futs.items():
            try:
                out[pid] = f.result()
            except OicError as e:
                out[pid] = {"error": str(e)}
    return out


# ---------- ejecucion
def migrate(dst, env_name, origin_instance, label, cars, activate, replace):
    """Por proyecto: importa el .car (o lo reemplaza, si se pidio y ya existe) y activa las integraciones de sus
    despliegues. Un proyecto con error no detiene el resto. Queda registrado en el historial."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    codes = sorted({d["code"] for c in cars for d in c["despliegues"]}) or ["(sin despliegue)"]
    run = {"id": f"{ts}_mig", "fecha": now_str(), "instancia": dst.instance, "origen": origin_instance,
           "destino": env_name, "codigo": ", ".join(codes), "nombre": label, "descripcion": "", "perfil": "",
           "tipo": "migracion", "proyectos": []}
    bar = st.progress(0.0, text=f"Pasando {len(cars)} proyectos a {env_name}...")
    for n, car in enumerate(cars, 1):
        pid, ints = car["proyecto"], integrations_of(car)
        r = {"proyecto": pid, "archivo": car["archivo"], "importacion": "", "estado": "",
             "integraciones": [], "error": ""}
        try:
            bar.progress((n - 0.8) / len(cars), text=f"{pid}: importando...")
            try:
                dst.import_project(car["archivo"], car["data"])
                r["importacion"] = "importado"
            except OicError as e:
                if e.status != 409:
                    raise
                if not replace:
                    r["importacion"] = "ya existe (omitido)"
                else:
                    bar.progress((n - 0.6) / len(cars), text=f"{pid}: ya existe, reemplazando...")
                    dst.import_project(car["archivo"], car["data"], replace=True)
                    r["importacion"] = "reemplazado"
            if activate and r["importacion"] != "ya existe (omitido)":
                for k, i in enumerate(ints, 1):
                    bar.progress((n - 0.5 + 0.5 * k / max(len(ints), 1)) / len(cars),
                                 text=f"{pid}: activando {i['code']} ({k}/{len(ints)})...")
                    fila = {**i, "activacion": "", "error": ""}
                    try:
                        fila["activacion"] = "activada" if dst.set_integration_status(pid, i["code"], i["version"]) \
                            else "ya estaba activa"
                    except OicError as e:
                        fila["activacion"] = "error"
                        fila["error"] = dst.activation_errors(pid, i["code"], i["version"]) or str(e)
                    r["integraciones"].append(fila)
            else:
                r["integraciones"] = [{**i, "activacion": "-", "error": ""} for i in ints]
        except Exception as e:  # un proyecto con error no detiene el resto
            r["error"] = str(e)
            r["integraciones"] = r["integraciones"] or [{**i, "activacion": "-", "error": ""} for i in ints]
        ok = sum(1 for i in r["integraciones"] if i["activacion"] in ("activada", "ya estaba activa"))
        if r["error"]:
            r["estado"] = "error"
        elif r["importacion"] == "ya existe (omitido)":
            r["estado"] = "omitido"
        else:
            r["estado"] = f"{ok}/{len(ints)} activas" if activate else r["importacion"]
        run["proyectos"].append(r)
        bar.progress(n / len(cars), text=f"{n}/{len(cars)} proyectos")
    bar.empty()
    record_run(run)
    ss.mig_last = run


def show_result():
    run = ss.get("mig_last")
    if not run:
        return
    st.markdown(f"#### Resultado · paso a {run['destino']} · {run['fecha']}")
    rows = run["proyectos"]
    st.dataframe(pd.DataFrame([{"Proyecto": r["proyecto"], "Importacion": r["importacion"] or "-",
                                "Activacion": r["estado"], "Error": r["error"]} for r in rows]),
                 hide_index=True, use_container_width=True,
                 column_config={"Error": st.column_config.TextColumn(width="large")})
    fallas = [(r["proyecto"], i) for r in rows for i in r["integraciones"] if i["activacion"] == "error"]
    errores = sum(1 for r in rows if r["error"])
    omitidos = sum(1 for r in rows if r["importacion"] == "ya existe (omitido)")
    msg = (f"{len(rows) - errores - omitidos} proyectos pasados" + (f", {omitidos} omitidos (ya existian)" if omitidos else "")
           + (f", {errores} con error" if errores else "") + (f", {len(fallas)} integraciones sin activar" if fallas else ""))
    (st.warning if errores or fallas or omitidos else st.success)(msg)
    if fallas:
        with st.expander(f"Integraciones que no se activaron ({len(fallas)})", expanded=True):
            st.dataframe(pd.DataFrame([{"Proyecto": p, "Integracion": i["code"], "Version": i["version"],
                                        "Error": i["error"]} for p, i in fallas]),
                         hide_index=True, use_container_width=True,
                         column_config={"Error": st.column_config.TextColumn(width="large")})


# ---------- vista
def migration_view(client, origin_cfg):
    st.caption("Importa los .car descargados en otra instancia OIC y activa las integraciones de cada despliegue.")
    env_name, env_cfg = pick_env(origin_cfg)
    if not env_cfg:
        return
    dst = OicClient.from_config(env_cfg)

    label, cars = pick_cars(client.instance)
    if not cars:
        return
    st.dataframe(pd.DataFrame([{"Proyecto": c["proyecto"], "Nombre": c["nombre"],
                                "Despliegue": ", ".join(d["code"] for d in c["despliegues"]) or "-",
                                "Integraciones": len(integrations_of(c)), "Archivo": c["archivo"]} for c in cars]),
                 hide_index=True, use_container_width=True)
    sin_dep = [c["proyecto"] for c in cars if not c["despliegues"]]
    if sin_dep:
        st.warning("Estos archivos no traen despliegue (se importan pero no se activa nada): " + ", ".join(sin_dep))

    check_key = (env_name, label, tuple(c["proyecto"] for c in cars))
    if st.button("Revisar destino", help="Solo lectura: si el proyecto ya existe y si sus conexiones estan configuradas"):
        with st.spinner(f"Consultando {env_cfg['instance']}..."):
            try:
                ss.mig_check = {"key": check_key, "res": check_target(dst, cars)}
            except OicError as e:
                ss.pop("mig_check", None)
                st.error(f"No se pudo conectar con {env_name}: {e}")
    chk = ss.get("mig_check")
    if chk and chk["key"] == check_key:
        res = chk["res"]
        st.dataframe(pd.DataFrame([{"Proyecto": pid, "En destino": "error" if v.get("error") else
                                    "ya existe" if v["existe"] else "nuevo",
                                    "Conexiones sin configurar": ", ".join(v.get("sin_configurar") or []) or "-",
                                    "Error": v.get("error", "")} for pid, v in res.items()]),
                     hide_index=True, use_container_width=True)
        if any(v.get("sin_configurar") for v in res.values()):
            st.warning("Hay conexiones sin configurar en destino: las integraciones que las usan no se van a poder "
                       "activar hasta configurarlas.")
        st.caption("Los proyectos nuevos traen sus conexiones del .car sin credenciales: hay que configurarlas en "
                   "destino antes de activar.")

    st.divider()
    pids = st.multiselect("Proyectos a pasar", [c["proyecto"] for c in cars],
                          default=[c["proyecto"] for c in cars], key=f"mig_sel_{label}")
    o = st.columns(2)
    activate = o[0].checkbox("Activar las integraciones del despliegue", True, key="mig_activate")
    replace = o[1].checkbox("Reemplazar el proyecto si ya existe en destino", False, key="mig_replace",
                            help="Sin esto, los proyectos que ya existen se omiten. Oracle no documenta el reemplazo "
                                 "de proyectos por API: si la instancia no lo acepta, se informa el error.")
    ok = st.checkbox(f"Confirmo que se importaran {len(pids)} proyectos en **{env_name}** "
                     f"({env_cfg['instance']})" + (" reemplazando los que ya existan" if replace else ""),
                     key=f"mig_confirm_{env_name}_{label}")
    if st.button(f"Pasar {len(pids)} proyectos a {env_name}", type="primary", disabled=not (pids and ok)):
        try:
            dst.ping()
        except OicError as e:
            st.error(f"No se pudo conectar con {env_name}, no se importo nada: {e}")
            return
        migrate(dst, env_name, client.instance, label, [c for c in cars if c["proyecto"] in pids], activate, replace)
    show_result()

