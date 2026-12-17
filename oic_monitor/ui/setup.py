"""Pantalla de configuracion de la conexion (Confidential App OAuth + instancia OIC).

La conexion vive en el navegador del usuario (cookie, ver browser_store): el servidor no guarda credenciales.
Al abrir la pagina se verifica contra OIC antes de entrar, porque da acceso a lo que la app guarda en el servidor
para esa instancia (inventarios, historial, .car descargados)."""
import json

import streamlit as st

from ..client import OicClient
from ..config import CONFIG_KEYS, config_missing
from ..environments import same_instance
from ..errors import OicError
from . import browser_store

ss = st.session_state
CAMPOS = {  # clave: (etiqueta, ayuda, es_secreto)
    "base_url": ("URL de diseno", "https://design.integration.<region>.ocp.oraclecloud.com", False),
    "instance": ("Instancia", "Nombre de la instancia OIC (integrationInstance)", False),
    "token_url": ("Token URL", "https://idcs-<tenant>.identity.oraclecloud.com/oauth2/v1/token", False),
    "client_id": ("Client ID", "Client ID de la Confidential App", False),
    "client_secret": ("Client Secret", "Client Secret de la Confidential App", True),
    "scope": ("Scope", "https://<guid>.integration.<region>.ocp.oraclecloud.com:443/ic/api/", False),
}
# datos de la sesion que dependen de la instancia conectada
SESSION_DATA = ("result", "dep_projects", "dl_scan", "dep_last", "mig_check", "mig_last", "cmp_result")


def check(cfg):
    """(True, mensaje) si el token y la API responden; (False, error) si no."""
    try:
        return True, f"Conexion correcta: {OicClient.from_config(cfg).ping()} proyectos visibles."
    except OicError as e:
        return False, str(e)
    except Exception as e:
        return False, f"No se pudo conectar: {e}"


def needs_setup() -> bool:
    """Carga la config de la sesion (la primera vez, desde el navegador) y dice si hay que mostrar la configuracion."""
    if "cfg" not in ss:
        start_session()
    return ss.setup


def start_session():
    saved = browser_store.load_cfg()
    ss.cfg, ss.cfg_saved = {}, bool(saved)  # ss.cfg solo se llena con una conexion verificada
    if not saved or config_missing(saved):
        open_setup(prefill=saved or {})
        return
    with st.spinner(f"Conectando con {saved['instance']}..."):
        ok, msg = check(saved)
    if ok:
        ss.cfg, ss.setup = saved, False
    else:
        open_setup(("error", f"La configuracion guardada en este navegador no funciono. {msg}"), prefill=saved)


def open_setup(msg=None, prefill=None):
    src = ss.cfg if prefill is None else prefill
    for k in CONFIG_KEYS:  # los widgets se inicializan desde la config vigente
        ss[f"w_{k}"] = src.get(k, "")
    ss.setup, ss.setup_msg = True, msg


def forget():
    """Borra la conexion y los ambientes de este navegador y vuelve a la pantalla de configuracion."""
    browser_store.forget_all()
    for k in SESSION_DATA:
        ss.pop(k, None)
    ss.cfg, ss.cfg_saved = {}, False
    open_setup(("success", "Se borro la configuracion de este navegador."))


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
             "o importa un archivo `oic_config.json`. Se guardan en este navegador, no en el servidor.")
    st.file_uploader("Importar oic_config.json", type=["json"], key="w_upload", on_change=import_config)
    c = st.columns(2)
    for n, (k, (label, ayuda, secreto)) in enumerate(CAMPOS.items()):
        c[n % 2].text_input(label, key=f"w_{k}", placeholder=ayuda, type="password" if secreto else "default")
    form = {k: (ss.get(f"w_{k}") or "").strip() for k in CONFIG_KEYS}
    faltan = config_missing(form)
    remember = st.checkbox("Recordar en este navegador", True,
                           help=f"Se guarda como cookie en este navegador durante {browser_store.MAX_AGE_DAYS} dias "
                                "(el servidor no la guarda). Desmarcalo en un equipo compartido.")

    b = st.columns([1, 1, 1, 3])
    if b[0].button("Probar conexion", disabled=bool(faltan), use_container_width=True):
        with st.spinner("Probando token y API..."):
            ok, msg = check(form)
        ss.setup_msg = ("success" if ok else "error", msg)
    if b[1].button("Guardar y continuar", type="primary", disabled=bool(faltan), use_container_width=True):
        with st.spinner("Probando token y API..."):
            ok, msg = check(form)
        if ok:
            if not same_instance(form, ss.cfg):  # otra instancia: lo cargado de la anterior ya no aplica
                for k in SESSION_DATA:
                    ss.pop(k, None)
            if remember:
                browser_store.save_cfg(form)
            elif ss.cfg_saved:
                browser_store.forget_cfg()
            ss.cfg, ss.cfg_saved, ss.setup = form, remember, False
            st.rerun()
        ss.setup_msg = ("error", msg)
    if not config_missing(ss.cfg) and b[2].button("Cancelar", use_container_width=True):
        ss.setup = False
        st.rerun()
    if faltan:
        st.caption("Faltan: " + ", ".join(CAMPOS[k][0] for k in faltan))
    if ss.get("setup_msg"):
        getattr(st, ss.setup_msg[0])(ss.setup_msg[1])
