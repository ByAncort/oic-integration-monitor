"""Barra lateral: conexion vigente y opciones de carga del inventario."""
from dataclasses import dataclass

import streamlit as st

from ..config import find_config
from ..storage import load_snapshot, snapshot_path
from .setup import open_setup

ss = st.session_state


@dataclass
class LoadRequest:
    """Lo que pidio el usuario en la barra lateral en esta ejecucion."""
    start: bool
    add_payloads: bool
    include_global: bool
    with_detail: bool
    with_payloads: bool


def sidebar(cfg) -> LoadRequest:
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
                                  help="Endpoints, conexiones, lookups, tracking y descripcion. "
                                       "Una consulta por integracion.")
        with_payloads = st.checkbox("Payloads de ejemplo (exporta cada proyecto)", True,
                                    help="Exporta cada proyecto (.car, solo lectura) y extrae los request/response "
                                         "de ejemplo configurados en cada trigger e invoke.")
        start = st.button("Cargar desde OIC", type="primary", use_container_width=True)

        if snapshot_path(instance).exists() and st.button("Abrir ultimo resultado guardado",
                                                          use_container_width=True):
            ss.result = load_snapshot(instance)
        add_payloads = ss.get("result") is not None and st.button(
            "Cargar payloads de ejemplo", use_container_width=True,
            help="Agrega (o actualiza) los payloads al resultado actual sin volver a cargar todo.")
    return LoadRequest(start, add_payloads, include_global, with_detail, with_payloads)
