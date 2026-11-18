"""Pestana Inventario: metricas, filtros, tabla de integraciones y detalle de la integracion seleccionada."""
import json

import pandas as pd
import streamlit as st

from ..inventory import SIN_PROYECTO, key_of

ROL = {"SOURCE": "Trigger", "TARGET": "Invoke"}
SAMPLE_KEYS = ("request_sample", "response_sample", "event_sample")
ICONO_DIR = {"trigger": "Trigger", "invoke": "Invoke", "interna": "Interna"}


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


def inventory_tab(res):
    """res: resultado de la carga (o snapshot); None si todavia no se cargo nada."""
    if not res:
        st.info("Pulsa **Cargar desde OIC** en la barra lateral, o abre el ultimo resultado guardado.")
        return

    df = pd.DataFrame(res["rows"])
    if df.empty:
        st.warning("No se encontraron integraciones.")
        return
    for col in ("trigger", "invokes", "creado", "creado_por", "activacion", "alcance"):  # snapshots antiguos
        if col not in df:
            df[col] = ""
    df["ultima_modificacion"] = pd.to_datetime(df["ultima_modificacion"], errors="coerce", utc=True).dt.tz_localize(None)
    df["estado_ui"] = df["estado"]
    details = res.get("details") or {}
    payloads = res.get("payloads")  # None = no cargados
    df["ejemplos"] = [sum(1 for a in (payloads or {}).get(key_of(p, i), []) for k in SAMPLE_KEYS if a.get(k))
                      for p, i in zip(df["proyecto"], df["id"])]
    projects = pd.DataFrame(res["projects"]) if res["projects"] else pd.DataFrame(columns=["id", "name", "description"])
    conn_long = (df.assign(conexion=df["conexiones"].fillna("").str.split("; ")).explode("conexion")
                 .assign(conexion=lambda x: x["conexion"].str.replace(r"\s*\(.*\)$", "", regex=True))
                 .query("conexion != ''"))

    st.caption(f"Instancia **{res['instance']}** · cargado {res['date']}"
               + ("" if details else " · _sin detalle por integracion_")
               + ("" if payloads is not None else " · _sin payloads de ejemplo_"))
    if res.get("errors"):
        with st.expander(f"{len(res['errors'])} consultas con error"):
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
