"""Configuracion guardada en el navegador de cada usuario (cookies), nunca en el servidor.

  oic_cfg          conexion OIC de origen (token_url, client_id, client_secret, scope, base_url, instance)
  oic_env_<hash>   un ambiente destino por cookie (mismos campos + nombre)

Python lee las cookies al abrir la pagina (st.context.cookies) y las escribe con un componente JS
(document.cookie). En el servidor solo estan en memoria mientras dura la sesion del usuario.
Las cookies son SameSite=Strict, Secure cuando la app se sirve por https, y con el path de la app.
"""
import base64
import hashlib
import json

import streamlit as st
import streamlit.components.v2 as components

from ..config import CONFIG_KEYS

ss = st.session_state
CFG_COOKIE = "oic_cfg"
ENV_PREFIX = "oic_env_"
MAX_AGE_DAYS = 90

# Recibe {"ops": [{"name", "value" (null = borrar), "maxAge"}]}. El path es el de la app (p.ej. /oic si va detras de
# un proxy con prefijo) para que la cookie no viaje a otras apps del mismo dominio.
_JS = """
export default function ({ data }) {
  const path = window.location.pathname.replace(/\\/+$/, "") || "/";
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  for (const op of (data && data.ops) || []) {
    const life = op.value === null ? "; Max-Age=0" : `; Max-Age=${op.maxAge}`;
    document.cookie = `${op.name}=${op.value ?? ""}; Path=${path}${life}; SameSite=Strict${secure}`;
  }
}
"""
_writer = components.component("oic_cookie_writer", js=_JS)


def _encode(obj) -> str:
    """JSON en base64url: solo caracteres validos en una cookie."""
    return base64.urlsafe_b64encode(json.dumps(obj, separators=(",", ":")).encode()).decode().rstrip("=")


def _decode(value):
    try:
        return json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
    except Exception:
        return None


def _clean(d) -> dict:
    return {k: str(d.get(k) or "").strip() for k in CONFIG_KEYS}


def _queue(name, value):
    ss.setdefault("_cookie_ops", []).append({"name": name, "value": value, "maxAge": MAX_AGE_DAYS * 86400})


def flush():
    """Aplica en el navegador las escrituras pendientes. Va al inicio de cada ejecucion: lo que se pide antes de un
    st.rerun() se escribe en la ejecucion siguiente. Cada lote usa una key nueva para que el JS corra una vez."""
    ops = ss.pop("_cookie_ops", None)
    if ops:
        ss._cookie_seq = ss.get("_cookie_seq", 0) + 1
        _writer(key=f"_cookie_writer_{ss._cookie_seq}", data={"ops": ops})


# ---------- conexion de origen
def load_cfg():
    """Conexion guardada en este navegador, o None. Refleja las cookies al abrir la pagina."""
    data = _decode(st.context.cookies.get(CFG_COOKIE) or "")
    return _clean(data) if isinstance(data, dict) else None


def save_cfg(cfg):
    _queue(CFG_COOKIE, _encode(_clean(cfg)))


def forget_cfg():
    _queue(CFG_COOKIE, None)


# ---------- ambientes destino
def _env_cookie(name):
    return ENV_PREFIX + hashlib.sha256(name.encode()).hexdigest()[:16]


def load_envs() -> dict:
    """Ambientes destino de este navegador: {nombre: config}. Se leen de las cookies una vez por sesion."""
    if "envs" not in ss:
        envs = {}
        for cname, raw in st.context.cookies.items():
            d = _decode(raw) if cname.startswith(ENV_PREFIX) else None
            if isinstance(d, dict) and d.get("name"):
                envs[str(d["name"])] = _clean(d)
        ss.envs = envs
    return ss.envs


def save_env(name, cfg):
    env = _clean(cfg)
    load_envs()[name] = env
    _queue(_env_cookie(name), _encode({"name": name, **env}))


def delete_env(name):
    load_envs().pop(name, None)
    _queue(_env_cookie(name), None)


def forget_all():
    """Borra de este navegador la conexion y todos los ambientes destino."""
    forget_cfg()
    for name in list(load_envs()):
        delete_env(name)
