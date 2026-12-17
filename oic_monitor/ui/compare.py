"""Pestana Comparar ambientes: versiones activas de cada integracion en dos instancias OIC (solo lectura)."""
import pandas as pd
import streamlit as st

from ..client import OicClient
from ..environments import IGUAL, RESULTADOS, SOLO_A, SOLO_B, compare_active, read_environment, same_instance
from ..storage import now_str, safe_name
from .browser_store import load_envs
from .environments import env_editor

ss = st.session_state
ACTUAL = ""  # opcion "conexion actual": no puede chocar con el nombre de un ambiente


def pick_pair(cfg):
    """Selectores de ambientes; devuelve ((etiqueta, config), (etiqueta, config))."""
    envs = load_envs()
    opts = [ACTUAL] + sorted(envs)
    if "cmp_b_next" in ss:  # ambiente recien guardado: queda elegido como B
        ss.cmp_b = ss.pop("cmp_b_next")
    for key, default in (("cmp_a", ACTUAL), ("cmp_b", opts[1] if len(opts) > 1 else ACTUAL)):
        if ss.get(key) not in opts:
            ss[key] = default

    def label(n):
        return f"Conexion actual  ·  {cfg['instance']}" if n == ACTUAL else f"{n}  ·  {envs[n]['instance']}"

    c = st.columns(2)
    out = []
    for col, key, title in ((c[0], "cmp_a", "Ambiente A"), (c[1], "cmp_b", "Ambiente B")):
        n = col.selectbox(title, opts, key=key, format_func=label)
        out.append((n or "Conexion actual", cfg if n == ACTUAL else envs[n]))
    return out


def run_compare(pair, include_global):
    data = []
    bar = st.progress(0.0)
    try:
        for k, (name, cfg) in enumerate(pair):
            side = "AB"[k]
            bar.progress(k / 2, text=f"{side} · {name}: obteniendo proyectos...")
            try:
                data.append(read_environment(
                    OicClient.from_config(cfg), include_global,
                    lambda p, t, k=k, s=side, n=name: bar.progress((k + p) / 2, text=f"{s} · {n}: {t}")))
            except Exception as e:
                st.error(f"No se pudo leer el ambiente {side} ({name}): {e}")
                return None
    finally:
        bar.empty()
    a, b = data
    return {"fecha": now_str(), "rows": compare_active(a, b), "proyectos": (a["projects"], b["projects"]),
            "errors": [f"{side} · {pid}: {e}" for side, d in (("A", a), ("B", b)) for pid, e in d["errors"].items()]}


def show_result(res, pair):
    (name_a, cfg_a), (name_b, cfg_b) = pair
    st.caption(f"**A** {name_a} ({cfg_a['instance']}, {res['proyectos'][0]} proyectos) · "
               f"**B** {name_b} ({cfg_b['instance']}, {res['proyectos'][1]} proyectos) · comparado {res['fecha']}")
    for side, n in zip("AB", res["proyectos"]):
        if not n:
            st.warning(f"El ambiente {side} no devolvio proyectos: revisa la instancia y los permisos de la conexion.")
    if res["errors"]:
        with st.expander(f"{len(res['errors'])} proyectos no se pudieron leer y quedaron fuera de la comparacion",
                         expanded=True):
            st.code("\n".join(res["errors"]))
    df = pd.DataFrame(res["rows"])
    if df.empty:
        st.info("No hay integraciones activas para comparar.")
        return

    n = df["resultado"].value_counts()
    solo_a, solo_b, iguales = (int(n.get(k, 0)) for k in (SOLO_A, SOLO_B, IGUAL))
    m = st.columns(5)
    m[0].metric("Integraciones activas", len(df), help="Activas en al menos uno de los dos ambientes")
    m[1].metric("Iguales", iguales)
    m[2].metric("Version distinta", len(df) - iguales - solo_a - solo_b)
    m[3].metric("Solo activas en A", solo_a)
    m[4].metric("Solo activas en B", solo_b)

    f = st.columns([3, 3, 3, 2], vertical_alignment="bottom")
    q = f[0].text_input("Buscar", key="cmp_q", placeholder="nombre o codigo...")
    projs = f[1].multiselect("Proyecto", sorted(df["proyecto"].unique()), key="cmp_proj")
    kinds = f[2].multiselect("Resultado", RESULTADOS, key="cmp_kind")
    only_diff = f[3].toggle("Solo diferencias", key="cmp_diff")
    view = df
    if q:
        view = view[(view["nombre"].astype(str) + " " + view["codigo"]).str.contains(q, case=False, regex=False)]
    if projs:
        view = view[view["proyecto"].isin(projs)]
    if kinds:
        view = view[view["resultado"].isin(kinds)]
    if only_diff:
        view = view[view["resultado"] != IGUAL]
    if view.empty:
        st.info("Sin diferencias: las versiones activas coinciden." if iguales == len(df) else
                "Ninguna integracion cumple los filtros.")
        return

    view = view.copy()
    for col in ("modificado_a", "modificado_b"):
        view[col] = pd.to_datetime(view[col], errors="coerce", utc=True).dt.tz_localize(None)
    st.caption(f"{len(view)} de {len(df)} integraciones")
    fecha = {"format": "YYYY-MM-DD HH:mm", "help": "Ultima modificacion de la version activa mas alta"}
    st.dataframe(view[["proyecto", "nombre", "codigo", "version_a", "version_b", "resultado", "modificado_a",
                       "modificado_b"]], hide_index=True, use_container_width=True, height=480,
                 column_config={
                     "proyecto": "Proyecto", "nombre": st.column_config.TextColumn("Nombre", width="medium"),
                     "codigo": "Codigo", "version_a": "Activa en A", "version_b": "Activa en B",
                     "resultado": "Resultado",
                     "modificado_a": st.column_config.DatetimeColumn("Modificada en A", **fecha),
                     "modificado_b": st.column_config.DatetimeColumn("Modificada en B", **fecha)})
    csv = view.assign(ambiente_a=f"{name_a} ({cfg_a['instance']})", ambiente_b=f"{name_b} ({cfg_b['instance']})")
    st.download_button("Descargar CSV", csv.to_csv(index=False, sep=";").encode("utf-8-sig"),
                       f"oic_comparacion_{safe_name(name_a)}_{safe_name(name_b)}.csv", "text/csv", key="cmp_csv")


def compare_tab(cfg):
    st.caption("Compara las versiones activas de cada integracion (mismo proyecto y codigo) entre dos ambientes OIC. "
               "Solo lectura: no modifica nada.")
    pair = pick_pair(cfg)
    with st.expander("Agregar o editar una conexion"):
        st.caption("Se guarda en este navegador (cookie), no en el servidor. Para editar o eliminar una, escribe su "
                   "nombre.")
        env_editor(cfg, "cmp_env", lambda name: ss.update(cmp_b_next=name), allow_same=True)
    if same_instance(pair[0][1], pair[1][1]):
        st.info("A y B son la misma instancia: sirve como prueba, todo deberia salir igual.")

    include_global = st.checkbox("Incluir integraciones sin proyecto", True, key="cmp_global")
    # el resultado solo se muestra para los ambientes y opciones con que se calculo
    key = (tuple(tuple(sorted(c.items())) for _, c in pair), include_global)
    if st.button("Comparar", type="primary", key="cmp_run"):
        ss.pop("cmp_result", None)
        res = run_compare(pair, include_global)
        if res:
            ss.cmp_result = {"key": key, "res": res}
    saved = ss.get("cmp_result")
    if saved and saved["key"] == key:
        show_result(saved["res"], pair)
