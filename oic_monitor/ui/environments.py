"""Alta / edicion de ambientes OIC (se guardan en el navegador). Lo usan Comparar ambientes y Pasar a otro ambiente."""
import streamlit as st

from ..config import config_missing
from ..environments import same_instance
from .browser_store import delete_env, load_envs, save_env
from .setup import CAMPOS, check

ss = st.session_state


def delete_button(name, key):
    with st.popover("Eliminar ambiente", use_container_width=True):
        st.write(f"¿Eliminar el ambiente **{name}** de la app? (No toca nada en OIC)")
        if st.button("Si, eliminar", key=key, type="primary"):
            delete_env(name)  # los selectores vuelven a un ambiente valido en la proxima ejecucion
            st.rerun()


def env_editor(origin_cfg, prefix, on_saved, allow_same=False):
    """Los campos parten de la conexion actual (o del ambiente, si ya existe) para cambiar solo lo necesario.
    prefix: distingue los widgets de cada vista. on_saved(nombre) corre antes de recargar la pagina.
    allow_same: permite guardar la misma instancia de la conexion actual (p.ej. comparar DEV con DEV)."""
    envs = load_envs()
    name = st.text_input("Nombre del ambiente", key=f"{prefix}_name", placeholder="Ej.: IST").strip()
    base = envs.get(name) or origin_cfg
    c = st.columns(2)
    form = {}
    for n, (k, (label, ayuda, secreto)) in enumerate(CAMPOS.items()):
        form[k] = c[n % 2].text_input(label, base.get(k, ""), key=f"{prefix}_{k}_{name}", placeholder=ayuda,
                                      type="password" if secreto else "default").strip()
    faltan = config_missing(form)
    if faltan:
        st.caption("Faltan: " + ", ".join(CAMPOS[k][0] for k in faltan))
    same = same_instance(form, origin_cfg)
    if same and allow_same:
        st.caption("Es la misma instancia de la conexion actual: para otro ambiente cambia la URL de diseno, la "
                   "instancia y las credenciales.")
    elif same:
        st.warning("La instancia es la misma del origen: cambia la URL de diseno o la instancia.")
    b = st.columns([1, 1, 1, 2])
    if b[0].button("Probar conexion", key=f"{prefix}_test", disabled=bool(faltan), use_container_width=True):
        with st.spinner("Probando token y API..."):
            ok, msg = check(form)
        (st.success if ok else st.error)(msg)
    if b[1].button("Guardar ambiente", key=f"{prefix}_save", type="primary", use_container_width=True,
                   disabled=not name or bool(faltan) or (same and not allow_same)):
        save_env(name, form)
        on_saved(name)
        st.rerun()
    if name in envs:
        with b[2]:
            delete_button(name, f"{prefix}_del")
