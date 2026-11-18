"""Archivos de la app en DATA_DIR: snapshots del inventario, historial de despliegues y .car descargados.
No hay credenciales aca. En un servidor varias sesiones escriben a la vez: el historial se modifica con un candado."""
import json
import re
import threading
from datetime import datetime

from .config import DATA_DIR

HISTORY_FILE = DATA_DIR / "historial_despliegues.json"
DOWNLOADS_DIR = DATA_DIR / "despliegues"
HISTORY_MAX = 300
_history_lock = threading.Lock()


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def safe_name(s) -> str:
    """Nombre apto para una ruta del servidor: la instancia viene de la configuracion que escribe el usuario."""
    return re.sub(r"[^\w.-]", "_", str(s)).strip(".") or "_"


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path, data, indent=2):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=indent, ensure_ascii=False), encoding="utf-8")


# ---------- snapshots del inventario
def snapshot_path(instance):
    return DATA_DIR / f"oic_snapshot_{safe_name(instance)}.json"


def save_snapshot(result):
    write_json(snapshot_path(result["instance"]), result, indent=None)


def load_snapshot(instance):
    return json.loads(snapshot_path(instance).read_text(encoding="utf-8"))


# ---------- .car descargados, por instancia de origen
def downloads_dir(instance):
    return DOWNLOADS_DIR / safe_name(instance)


# ---------- historial de despliegues
def load_history() -> list:
    return read_json(HISTORY_FILE, [])


def update_history(change):
    """Lee el historial, aplica change(hist) (lo modifica en el lugar) y lo guarda, sin pisar a otra sesion."""
    with _history_lock:
        hist = load_history()
        change(hist)
        write_json(HISTORY_FILE, hist[-HISTORY_MAX:])


def record_run(run):
    update_history(lambda hist: hist.append(run))
