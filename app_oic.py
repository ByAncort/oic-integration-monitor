"""
Vista Streamlit del inventario de integraciones OIC (autenticacion OAuth2 client_credentials).

  py -m pip install streamlit
  py -m streamlit run app_oic.py

Credenciales: oic_config.json junto al programa, o se ingresan en la pantalla de configuracion de la app
(y se guardan en %APPDATA%\\OIC-Monitor en la version .exe).
"""
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from oic_integraciones import (CONFIG_KEYS, DATA_DIR, USER_CONFIG_FILE, OicClient, OicError, compact,
                               config_missing, extract_payloads, find_config, first, load_config, save_config,
                               to_row)

HERE = DATA_DIR  # snapshots: junto al .py en desarrollo, en %APPDATA%\OIC-Monitor en el .exe
SIN_PROYECTO = "(sin proyecto)"
ICONO_ESTADO = {"ACTIVATED": "🟢", "CONFIGURED": "🟡", "FAILEDACTIVATION": "🔴", "FAILED": "🔴"}
ROL = {"SOURCE": "Trigger", "TARGET": "Invoke"}

st.set_page_config(page_title="Integraciones OIC", page_icon="🔌", layout="wide")
ss = st.session_state


def snapshot_path(instance):
    HERE.mkdir(parents=True, exist_ok=True)
    return HERE / f"oic_snapshot_{instance}.json"


def key_of(pid, iid):
    return f"{pid}||{iid}"


# ------------------------------------------------------------------ carga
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


def save_snapshot(result):
    snapshot_path(result["instance"]).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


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


# ------------------------------------------------------------------ detalle de una integracion
ICONO_DIR = {"trigger": "⚡ Trigger", "invoke": "➡️ Invoke", "interna": "⚙️ Interna"}


def code_lang(s):
    s = (s or "").lstrip()
    return "json" if s[:1] in "{[" else "xml" if s[:1] == "<" else None


def show_payloads(acts):
    if acts is None:
        st.info("Payloads no disponibles. Se obtienen exportando cada proyecto (boton **Cargar payloads de "
                "ejemplo** en la barra lateral); las integraciones sin proyecto no se pueden exportar "
                "individualmente en esta instancia.")
        return
    if not acts:
        st.write("La integracion no tiene acciones configuradas en el export.")
        return
    st.download_button("Descargar payloads (JSON)", json.dumps(acts, indent=2, ensure_ascii=False),
                       "payloads.json", "application/json", key="dl_payloads")
    for a in acts:
        linea = " ".join(x for x in (a.get("verbo"), a.get("recurso") or a.get("soap_servicio")) if x)
        titulo = f"{ICONO_DIR.get(a['direccion'], a['direccion'])} · **{a['accion']}** · {a['adaptador']}"
        tiene = any(a.get(k) for k in ("request_sample", "response_sample", "event_sample"))
        with st.expander(f"{titulo}  {'`' + linea + '`' if linea else ''}", expanded=tiene):
            meta = {"Conexion": a.get("conexion"), "Request": a.get("request_media"),
                    "Response": a.get("response_media"), "Query params": a.get("query_params"),
                    "Evento": a.get("evento"), "Operacion": a.get("operacion"),
                    "Servicio SOAP": a.get("soap_servicio"), "Puerto SOAP": a.get("soap_puerto"),
                    "WSDL": a.get("wsdl"), "Operation path": a.get("operation_path")}
            st.markdown("  \n".join(f"**{k}:** `{v}`" for k, v in meta.items() if v))
            if not tiene:
                st.caption("Sin payload de ejemplo (configurado con schema/XSD o sin cuerpo).")
            cols = st.columns(2) if a.get("request_sample") and a.get("response_sample") else [st.container()]
            if a.get("request_sample"):
                with cols[0]:
                    st.markdown("**Request de ejemplo**")
                    st.code(a["request_sample"], language=code_lang(a["request_sample"]))
            if a.get("response_sample"):
                with cols[-1]:
                    st.markdown("**Response de ejemplo**")
                    st.code(a["response_sample"], language=code_lang(a["response_sample"]))
            if a.get("event_sample") and a.get("event_sample") != a.get("request_sample"):
                st.markdown("**Evento de ejemplo**")
                st.code(a["event_sample"], language=code_lang(a["event_sample"]))


def show_detail(r, d, acts=None):
    with st.container(border=True):
        st.subheader(f"{r['nombre']}  ·  {r['codigo']} v{r['version']}")
        st.write(r["descripcion"] or "_Sin descripcion en OIC_")
        c = st.columns(5)
        c[0].markdown(f"**Proyecto**  \n{r['proyecto']}")
        c[1].markdown(f"**Estado**  \n{r['estado_ui']}  \n{r.get('activacion') or ''}")
        c[2].markdown(f"**Patron / estilo**  \n{r['patron'] or '-'} · {r.get('estilo') or '-'}")
        c[3].markdown(f"**Alcance**  \n{r.get('alcance') or '-'}")
        pct = r.get("completitud")
        c[4].markdown(f"**Completitud**  \n{f'{pct}%' if pct not in (None, '') else '-'}")
        c = st.columns(3)
        c[0].markdown(f"**Creado**  \n{str(r.get('creado', ''))[:16].replace('T', ' ')}  \n{r.get('creado_por') or ''}")
        c[1].markdown(f"**Modificado**  \n{str(r.get('ultima_modificacion', ''))[:16]}  \n{r.get('modificado_por') or ''}")
        c[2].markdown(f"**Trazas**  \nflujo: {'si' if r.get('trazas') else 'no'} · payload: "
                      f"{'si' if r.get('trazas_payload') else 'no'}  \nprogramada: {'si' if r.get('programada') else 'no'}")
        if r.get("endpoint_uri"):
            st.markdown("**Endpoint URI**")
            st.code(r["endpoint_uri"], language=None)

        t0, t1, t2, t3, t4, t5 = st.tabs(["Payloads", "Endpoints", "Conexiones", "Dependencias", "Tracking", "JSON"])
        with t0:
            show_payloads(acts)
        if not d:
            st.info("Sin detalle cargado (activa 'Consultar detalle' y vuelve a cargar).")
            return
        with t1:
            eps = [{"Rol": ROL.get(e.get("role"), e.get("role")), "Accion": e.get("name"),
                    "Conexion": (e.get("connection") or {}).get("id")} for e in d.get("endPoints") or []]
            if eps:
                st.dataframe(pd.DataFrame(eps), hide_index=True, use_container_width=True)
            else:
                st.write("-")
        with t2:
            cons = [{"Conexion": x.get("id"), "Nombre": x.get("name"), "Tipo": x.get("displayName") or x.get("type"),
                     "Rol": ROL.get(x.get("role"), x.get("role")), "Estado": x.get("status"), "Usos": x.get("usage"),
                     "Override": ((x.get("overrideProperties") or {}).get("code") or "") if x.get("override") else "",
                     "Proyecto override": (x.get("overrideProperties") or {}).get("projectCode", "")}
                    for x in (d.get("dependencies") or {}).get("connections") or []]
            if cons:
                st.dataframe(pd.DataFrame(cons), hide_index=True, use_container_width=True)
            else:
                st.write("-")
        with t3:
            deps = d.get("dependencies") or {}
            for label, k in (("Lookups", "lookups"), ("Librerias", "libraries"), ("Certificados", "certificates")):
                items = deps.get(k) or []
                st.markdown(f"**{label}** ({len(items)})")
                if items:
                    st.dataframe(pd.DataFrame(items), hide_index=True, use_container_width=True)
        with t4:
            tv = [{"Variable": v.get("name"), "Principal": v.get("primary", False), "XPath": v.get("xpath")}
                  for v in d.get("trackingVariables") or [] if v.get("xpath")]
            st.markdown(f"**Nombre de instancia:** {d.get('trackingInstanceName') or '-'}")
            if tv:
                st.dataframe(pd.DataFrame(tv), hide_index=True, use_container_width=True)
            else:
                st.write("-")
            st.markdown(f"**Smart tags:** {d.get('smartTags') or '-'}  \n**Keywords:** {d.get('keywords') or '-'}")
        with t5:
            st.json(d, expanded=False)


# ------------------------------------------------------------------ barra lateral
# ------------------------------------------------------------------ configuracion de la conexion
CAMPOS = {  # clave: (etiqueta, ayuda, es_secreto)
    "base_url": ("URL de diseno", "https://design.integration.<region>.ocp.oraclecloud.com", False),
    "instance": ("Instancia", "Nombre de la instancia OIC (integrationInstance)", False),
    "token_url": ("Token URL", "https://idcs-<tenant>.identity.oraclecloud.com/oauth2/v1/token", False),
    "client_id": ("Client ID", "Client ID de la Confidential App", False),
    "client_secret": ("Client Secret", "Client Secret de la Confidential App", True),
    "scope": ("Scope", "https://<guid>.integration.<region>.ocp.oraclecloud.com:443/ic/api/", False),
}

if "cfg" not in ss:  # oic_config.json junto al programa, o el guardado por el usuario
    ss.cfg = {k: v for k, v in load_config().items() if k in CONFIG_KEYS}


def open_setup():
    for k in CONFIG_KEYS:  # los widgets se inicializan desde la config vigente
        ss[f"w_{k}"] = ss.cfg.get(k, "")
    ss.setup, ss.setup_msg = True, None


def import_config():
    f = ss.get("w_upload")
    if not f:
        return
    try:
        data = json.loads(f.getvalue().decode("utf-8-sig"))
    except Exception:
        ss.setup_msg = ("error", "El archivo no es un JSON valido.")
        return
    for k in CONFIG_KEYS:
        if data.get(k):
            ss[f"w_{k}"] = str(data[k])
    ss.setup_msg = ("success", "Configuracion importada. Pruebala y guardala.")


def setup_screen():
    st.title("🔌 Integraciones OIC · Configuracion")
    st.write("Ingresa los datos de la Confidential App (OAuth *client credentials*) y de la instancia OIC, "
             "o importa un archivo `oic_config.json`.")
    st.file_uploader("Importar oic_config.json", type=["json"], key="w_upload", on_change=import_config)
    c = st.columns(2)
    for n, (k, (label, ayuda, secreto)) in enumerate(CAMPOS.items()):
        c[n % 2].text_input(label, key=f"w_{k}", placeholder=ayuda, type="password" if secreto else "default")
    form = {k: (ss.get(f"w_{k}") or "").strip() for k in CONFIG_KEYS}
    faltan = config_missing(form)
    remember = st.checkbox("Recordar en este equipo", True,
                           help=f"Se guarda en {USER_CONFIG_FILE} (solo para tu usuario de Windows).")

    b = st.columns([1, 1, 1, 3])
    if b[0].button("Probar conexion", disabled=bool(faltan), use_container_width=True):
        with st.spinner("Probando token y API..."):
            try:
                total = OicClient.from_config(form).ping()
                ss.setup_msg = ("success", f"Conexion correcta: {total} proyectos visibles.")
            except OicError as e:
                ss.setup_msg = ("error", str(e))
            except Exception as e:
                ss.setup_msg = ("error", f"No se pudo conectar: {e}")
    if b[1].button("Guardar y continuar", type="primary", disabled=bool(faltan), use_container_width=True):
        ss.cfg = form
        if remember:
            save_config(form)
        ss.setup = False
        st.rerun()
    if not config_missing(ss.cfg) and b[2].button("Cancelar", use_container_width=True):
        ss.setup = False
        st.rerun()
    if faltan:
        st.caption("Faltan: " + ", ".join(CAMPOS[k][0] for k in faltan))
    if ss.get("setup_msg"):
        getattr(st, ss.setup_msg[0])(ss.setup_msg[1])


if "setup" not in ss:
    ss.setup = False
    if config_missing(ss.cfg):
        open_setup()
if ss.setup:
    setup_screen()
    st.stop()

cfg = ss.cfg
base_url, instance = cfg["base_url"], cfg["instance"]
with st.sidebar:
    st.header("Conexion OIC")
    st.markdown(f"**{instance}**  \n`{base_url.replace('https://', '')}`")
    origen = find_config()
    st.caption(f"Config: {origen}" if origen.exists() else "Config: solo en esta sesion (no guardada)")
    st.button("Editar configuracion", on_click=open_setup, use_container_width=True)
    st.divider()
    include_global = st.checkbox("Incluir integraciones sin proyecto", True)
    with_detail = st.checkbox("Consultar detalle de cada integracion", True,
                              help="Endpoints, conexiones, lookups, tracking y descripcion. Una consulta por integracion.")
    with_payloads = st.checkbox("Payloads de ejemplo (exporta cada proyecto)", True,
                                help="Exporta cada proyecto (.car, solo lectura) y extrae los request/response de "
                                     "ejemplo configurados en cada trigger e invoke.")
    start = st.button("Cargar desde OIC", type="primary", use_container_width=True)

    snap = snapshot_path(instance)
    if snap.exists() and st.button("Abrir ultimo resultado guardado", use_container_width=True):
        ss.result = json.loads(snap.read_text(encoding="utf-8"))
    add_payloads = ss.get("result") is not None and st.button(
        "Cargar payloads de ejemplo", use_container_width=True,
        help="Agrega (o actualiza) los payloads al resultado actual sin volver a cargar todo.")


def make_client():
    return OicClient.from_config(ss.cfg)


try:
    if start:
        ss.result = run_load(make_client(), include_global, with_detail, with_payloads)
    elif add_payloads:
        bar = st.progress(0.0, text="Exportando proyectos...")
        load_payloads(make_client(), ss.result, bar)
        save_snapshot(ss.result)
        bar.empty()
except OicError as e:
    st.error(str(e))
except Exception as e:
    st.error(f"Error consultando OIC: {e}")

# ------------------------------------------------------------------ vista
st.title("🔌 Integraciones OIC")
res = ss.get("result")
if not res:
    st.info("Pulsa **Cargar desde OIC** en la barra lateral, o abre el ultimo resultado guardado.")
    st.stop()

df = pd.DataFrame(res["rows"])
if df.empty:
    st.warning("No se encontraron integraciones.")
    st.stop()
for col in ("trigger", "invokes", "creado", "creado_por", "activacion", "alcance"):  # snapshots antiguos
    if col not in df:
        df[col] = ""
df["ultima_modificacion"] = pd.to_datetime(df["ultima_modificacion"], errors="coerce", utc=True).dt.tz_localize(None)
df["estado_ui"] = df["estado"].map(lambda s: f"{ICONO_ESTADO.get(s, '⚪')} {s}")
details = res.get("details") or {}
payloads = res.get("payloads")  # None = no cargados
SAMPLE_KEYS = ("request_sample", "response_sample", "event_sample")
df["ejemplos"] = [sum(1 for a in (payloads or {}).get(f"{p}||{i}", []) for k in SAMPLE_KEYS if a.get(k))
                  for p, i in zip(df["proyecto"], df["id"])]
projects = pd.DataFrame(res["projects"]) if res["projects"] else pd.DataFrame(columns=["id", "name", "description"])
conn_long = (df.assign(conexion=df["conexiones"].fillna("").str.split("; ")).explode("conexion")
             .assign(conexion=lambda x: x["conexion"].str.replace(r"\s*\(.*\)$", "", regex=True))
             .query("conexion != ''"))

st.caption(f"Instancia **{res['instance']}** · cargado {res['date']}"
           + ("" if details else " · _sin detalle por integracion_")
           + ("" if payloads is not None else " · _sin payloads de ejemplo_"))
if res.get("errors"):
    with st.expander(f"⚠️ {len(res['errors'])} consultas con error"):
        st.code("\n".join(res["errors"]))

m = st.columns(7)
m[0].metric("Proyectos", len(projects))
m[1].metric("Integraciones", len(df))
m[2].metric("Activas", int((df["estado"] == "ACTIVATED").sum()))
m[3].metric("Configuradas", int((df["estado"] == "CONFIGURED").sum()))
m[4].metric("Conexiones usadas", conn_long["conexion"].nunique())
m[5].metric("Sin descripcion", int((df["descripcion"].fillna("") == "").sum()))
m[6].metric("Con payload de ejemplo", int((df["ejemplos"] > 0).sum()) if payloads is not None else "-")

f1, f2, f3, f4, f5 = st.columns([3, 3, 2, 2, 3])
q = f1.text_input("Buscar", placeholder="nombre, codigo, descripcion, conexion, accion...")
sel_proj = f2.multiselect("Proyecto", sorted(df["proyecto"].unique()))
sel_st = f3.multiselect("Estado", sorted(df["estado"].dropna().unique()))
sel_pat = f4.multiselect("Patron", sorted(p for p in df["patron"].dropna().unique() if p))
sel_con = f5.multiselect("Conexion", sorted(conn_long["conexion"].unique()))

view = df
if q:
    blob = view[["nombre", "codigo", "descripcion", "conexiones", "trigger", "invokes", "modificado_por",
                 "proyecto"]].astype(str).agg(" ".join, axis=1)
    view = view[blob.str.contains(q, case=False, regex=False)]
if sel_proj:
    view = view[view["proyecto"].isin(sel_proj)]
if sel_st:
    view = view[view["estado"].isin(sel_st)]
if sel_pat:
    view = view[view["patron"].isin(sel_pat)]
if sel_con:
    view = view[view.index.isin(conn_long[conn_long["conexion"].isin(sel_con)].index)]

tab_int, tab_proj, tab_con = st.tabs([f"Integraciones ({len(view)})", "Por proyecto", "Por conexion"])

with tab_int:
    event = st.dataframe(
        view[["proyecto", "nombre", "descripcion", "codigo", "version", "estado_ui", "patron",
              "trigger", "invokes", "ejemplos", "ultima_modificacion", "modificado_por"]],
        hide_index=True, use_container_width=True, height=480,
        on_select="rerun", selection_mode="single-row",
        column_config={
            "proyecto": "Proyecto",
            "nombre": st.column_config.TextColumn("Nombre", width="medium"),
            "descripcion": st.column_config.TextColumn("Descripcion", width="large"),
            "codigo": "Codigo", "version": "Version", "estado_ui": "Estado", "patron": "Patron",
            "trigger": st.column_config.TextColumn("Trigger", width="medium"),
            "invokes": st.column_config.TextColumn("Invokes", width="medium"),
            "ejemplos": st.column_config.NumberColumn("Ejemplos", help="Payloads de ejemplo configurados"),
            "ultima_modificacion": st.column_config.DatetimeColumn("Ult. modificacion", format="YYYY-MM-DD HH:mm"),
            "modificado_por": "Modificado por",
        })

    picked = event.selection.rows if event and event.selection else []
    if picked:
        r = view.iloc[picked[0]]
        k = key_of(r["proyecto"], r["id"])
        acts = None if payloads is None else payloads.get(k, [] if r["proyecto"] != SIN_PROYECTO else None)
        show_detail(r, details.get(k), acts)
    else:
        st.caption("Selecciona una fila para ver el detalle completo de la integracion.")

    csv = view.drop(columns=["estado_ui"]).to_csv(index=False, sep=";").encode("utf-8-sig")
    st.download_button("Descargar CSV", csv, f"oic_integraciones_{res['instance']}.csv", "text/csv")

with tab_proj:
    counts = view.pivot_table(index="proyecto", columns="estado", values="codigo", aggfunc="count", fill_value=0)
    counts["Total"] = counts.sum(axis=1)
    counts = counts.sort_values("Total", ascending=False)
    st.bar_chart(counts.drop(columns="Total"), horizontal=True, height=max(300, 22 * len(counts)))
    summary = (projects.rename(columns={"id": "proyecto", "name": "Nombre", "description": "Descripcion"})
               .merge(counts.reset_index(), on="proyecto", how="right").fillna({"Descripcion": ""}))
    st.dataframe(summary, hide_index=True, use_container_width=True,
                 column_config={"Descripcion": st.column_config.TextColumn(width="large")})

with tab_con:
    cl = conn_long[conn_long.index.isin(view.index)]
    if cl.empty:
        st.info("Sin datos de conexiones (requiere 'Consultar detalle').")
    else:
        by_con = (cl.groupby("conexion").agg(Integraciones=("codigo", "nunique"), Proyectos=("proyecto", "nunique"),
                                             Lista=("codigo", lambda s: ", ".join(sorted(set(s)))))
                  .sort_values("Integraciones", ascending=False).reset_index())
        st.dataframe(by_con, hide_index=True, use_container_width=True,
                     column_config={"conexion": "Conexion", "Lista": st.column_config.TextColumn(width="large")})
