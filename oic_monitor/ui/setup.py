"""Pantalla de configuracion de la conexion (Confidential App OAuth + instancia OIC)."""
import json

import streamlit as st

from ..client import OicClient
from ..config import CONFIG_KEYS, USER_CONFIG_FILE, config_missing, load_config, save_config
from ..errors import OicError

ss = st.session_state
CAMPOS = {  # clave: (etiqueta, ayuda, es_secreto)
    "base_url": ("URL de diseno", "https://design.integration.<region>.ocp.oraclecloud.com", False),
    "instance": ("Instancia", "Nombre de la instancia OIC (integrationInstance)", False),
    "token_url": ("Token URL", "https://idcs-<tenant>.identity.oraclecloud.com/oauth2/v1/token", False),
    "client_id": ("Client ID", "Client ID de la Confidential App", False),
    "client_secret": ("Client Secret", "Client Secret de la Confidential App", True),
    "scope": ("Scope", "https://<guid>.integration.<region>.ocp.oraclecloud.com:443/ic/api/", False),
}


def needs_setup() -> bool:
    """Carga la config vigente en la sesion y dice si hay que mostrar la pantalla de configuracion."""
    if "cfg" not in ss:  # oic_config.json junto al programa, o el guardado por el usuario
        ss.cfg = {k: v for k, v in load_config().items() if k in CONFIG_KEYS}
    if "setup" not in ss:
        ss.setup = False
        if config_missing(ss.cfg):
            open_setup()
    return ss.setup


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
    st.title("Integraciones OIC · Configuracion")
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
