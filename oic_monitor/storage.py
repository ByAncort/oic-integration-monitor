"""Archivos locales de la app: snapshots del inventario, historial de despliegues y .car descargados."""
import json
from datetime import datetime

from .config import DATA_DIR

HISTORY_FILE = DATA_DIR / "historial_despliegues.json"
DOWNLOADS_DIR = DATA_DIR / "despliegues"
HISTORY_MAX = 300


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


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
    return DATA_DIR / f"oic_snapshot_{instance}.json"


def save_snapshot(result):
    write_json(snapshot_path(result["instance"]), result, indent=None)


def load_snapshot(instance):
    return json.loads(snapshot_path(instance).read_text(encoding="utf-8"))


# ---------- historial de despliegues
def load_history() -> list:
    return read_json(HISTORY_FILE, [])


def save_history(hist):
    write_json(HISTORY_FILE, hist[-HISTORY_MAX:])


def record_run(run):
    hist = load_history()
    hist.append(run)
    save_history(hist)
