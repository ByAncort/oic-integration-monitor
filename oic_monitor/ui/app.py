"""Arma la pagina en cada ejecucion de Streamlit: configuracion, barra lateral, carga y pestanas."""
import streamlit as st

from ..client import OicClient
from ..errors import OicError
from . import browser_store
from .compare import compare_tab
from .deployments import deployments_tab
from .inventory import inventory_tab
from .loader import add_payloads, run_load
from .setup import needs_setup, setup_screen
from .sidebar import sidebar

ss = st.session_state


def make_client():
    return OicClient.from_config(ss.cfg)


def main():
    st.set_page_config(page_title="Integraciones OIC", layout="wide")
    browser_store.flush()
    if needs_setup():
        setup_screen()
        return

    req = sidebar(ss.cfg)
    try:
        if req.start:
            ss.result = run_load(make_client(), req.include_global, req.with_detail, req.with_payloads)
        elif req.add_payloads:
            add_payloads(make_client(), ss.result)
    except OicError as e:
        st.error(str(e))
    except Exception as e:
        st.error(f"Error consultando OIC: {e}")

    st.title("Integraciones OIC")
    tab_inv, tab_cmp, tab_dep = st.tabs(["Inventario", "Comparar ambientes", "Despliegues"])
    with tab_dep:
        deployments_tab(make_client())
    with tab_inv:
        inventory_tab(ss.get("result"))
    with tab_cmp:
        compare_tab(ss.cfg)
