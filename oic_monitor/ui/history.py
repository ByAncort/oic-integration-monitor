"""Vista Historial: ejecuciones sobre despliegues y deshacer los cambios hechos en OIC."""
import pandas as pd
import streamlit as st

from ..errors import OicError
from ..storage import HISTORY_FILE, load_history, now_str, save_history

ss = st.session_state
ACCIONES_DESHACER = {"creado": "se elimina", "actualizado": "se restaura como estaba",
                     "eliminado": "se vuelve a crear como estaba"}
TIPOS = {"eliminacion": "Eliminacion", "descarga": "Descarga", "migracion": "Paso a otro ambiente"}


def later_changes(hist, idx, run, pid):
    """Ejecuciones posteriores (no deshechas) que tocaron el mismo despliegue en el mismo proyecto."""
    out = []
    for h in hist[idx + 1:]:
        if h.get("instancia") == run.get("instancia") and h.get("codigo") == run.get("codigo"):
            for r in h.get("proyectos", []):
                if r["proyecto"] == pid and r.get("accion") and not r.get("deshecho"):
                    out.append(h["fecha"])
    return out


def undo_run(client, run_id, pids):
    hist = load_history()
    for run in hist:
        if run["id"] != run_id:
            continue
        for r in run["proyectos"]:
            if r["proyecto"] not in pids or r.get("deshecho") or r.get("accion") not in ACCIONES_DESHACER:
                continue
            try:
                client.restore_deployment(r["proyecto"], run["codigo"], r.get("anterior"))
                r["deshecho"], r["deshecho_fecha"] = True, now_str()
                r.pop("error_deshacer", None)
            except OicError as e:
                r["error_deshacer"] = str(e)
    save_history(hist)
    ss.pop("dl_scan", None)  # las versiones en OIC cambiaron: hay que volver a buscar


def history_view(client):
    hist = load_history()
    # los pasos a otro ambiente se registran con la instancia destino; se muestran tambien desde el origen
    mine = [(i, h) for i, h in enumerate(hist) if client.instance in (h.get("instancia"), h.get("origen"))]
    if not mine:
        st.info("Aun no hay ejecuciones registradas en esta instancia.")
        return
    st.caption(f"{len(mine)} ejecuciones · historial en {HISTORY_FILE}")
    for idx, run in reversed(mine):
        rs = run.get("proyectos", [])
        hechos = [r for r in rs if r.get("accion")]
        deshechos = sum(1 for r in hechos if r.get("deshecho"))
        estado = " · deshecho" if hechos and deshechos == len(hechos) else \
            (f" · {deshechos}/{len(hechos)} deshechos" if deshechos else "")
        destino = f" → {run['destino']}" if run.get("destino") else ""
        titulo = (f"{run['fecha']} · {TIPOS.get(run.get('tipo'), 'Despliegue')}{destino} `{run['codigo']}` · "
                  f"{len(rs)} proyecto(s)" + (f" · perfil *{run['perfil']}*" if run.get("perfil") else "") + estado)
        with st.expander(titulo):
            if run.get("descripcion"):
                st.caption(run["descripcion"])
            filas = []
            for r in rs:
                later = later_changes(hist, idx, run, r["proyecto"])
                filas.append({"Proyecto": r["proyecto"],
                              "Accion": r.get("accion") or r.get("importacion") or "(solo export)",
                              "Integraciones": len(r.get("integraciones") or []),
                              "Estado": r.get("estado") or ("deshecho " + r.get("deshecho_fecha", "") if r.get("deshecho")
                                                            else "modificado despues" if later
                                                            else "vigente" if r.get("accion") else "-"),
                              "Archivo": r.get("archivo") or "", "Error": r.get("error_deshacer") or r.get("error") or ""})
            st.dataframe(pd.DataFrame(filas), hide_index=True, use_container_width=True)

            undoable = [r for r in rs if r.get("accion") in ACCIONES_DESHACER and not r.get("deshecho")]
            if not undoable:
                continue
            conflict = {r["proyecto"] for r in undoable if later_changes(hist, idx, run, r["proyecto"])}
            pids = st.multiselect("Proyectos a deshacer", [r["proyecto"] for r in undoable],
                                  default=[r["proyecto"] for r in undoable if r["proyecto"] not in conflict],
                                  # la key incluye los conflictos: si cambian, se recalcula la seleccion por defecto
                                  key=f"undo_sel_{run['id']}_{'-'.join(sorted(conflict))}")
            for r in undoable:
                if r["proyecto"] in pids:
                    ant = r.get("anterior")
                    extra = f" ({len(ant['integrations'])} integraciones)" if ant else ""
                    st.caption(f"• {r['proyecto']}: {r['accion']} → {ACCIONES_DESHACER[r['accion']]}{extra}")
            if conflict:
                st.warning("Estos proyectos fueron modificados por una ejecucion posterior; deshacer esta ejecucion "
                           "pisaria esos cambios: " + ", ".join(sorted(conflict)))
            ok = st.checkbox("Confirmo deshacer los cambios seleccionados en OIC", key=f"undo_ok_{run['id']}")
            if st.button("Deshacer", key=f"undo_{run['id']}", disabled=not (ok and pids)):
                with st.spinner("Deshaciendo..."):
                    undo_run(client, run["id"], pids)
                st.rerun()
