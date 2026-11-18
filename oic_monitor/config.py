"""Rutas de la app y configuracion de la conexion.

Los datos van en oic_config.json: token_url, client_id, client_secret, scope, base_url, instance.
Cualquiera se puede sobrescribir con variables de entorno OIC_<CLAVE> (p.ej. OIC_CLIENT_SECRET).
"""
import json
import os
import sys
from pathlib import Path

DEFAULT_BASE = "https://design.integration.sa-santiago-1.ocp.oraclecloud.com"
DEFAULT_INSTANCE = ""  # se define en oic_config.json

FROZEN = getattr(sys, "frozen", False)  # empaquetado con PyInstaller
# Carpeta de la app: junto al .exe si esta empaquetado, si no la raiz del proyecto
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent
# Datos del usuario (config guardada desde la app, snapshots): fuera del .exe para poder compartirlo limpio
DATA_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "OIC-Monitor" if FROZEN else APP_DIR
CONFIG_FILE = APP_DIR / "oic_config.json"
USER_CONFIG_FILE = DATA_DIR / "oic_config.json"
CONFIG_KEYS = ("token_url", "client_id", "client_secret", "scope", "base_url", "instance")


def find_config() -> Path:
    """oic_config.json junto al .exe/proyecto; si no hay, el guardado por el usuario en DATA_DIR."""
    return CONFIG_FILE if CONFIG_FILE.exists() else USER_CONFIG_FILE


def save_config(cfg: dict, path: Path = None) -> Path:
    path = path or USER_CONFIG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({k: cfg.get(k, "") for k in CONFIG_KEYS}, indent=2), encoding="utf-8")
    return path


def config_missing(cfg: dict) -> list:
    return [k for k in CONFIG_KEYS if not cfg.get(k)]


def load_config(path: Path = None) -> dict:
    """Lee oic_config.json; las variables de entorno OIC_<CLAVE> (p.ej. OIC_CLIENT_SECRET) lo sobrescriben."""
    path = Path(path) if path else find_config()
    cfg = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    for k in CONFIG_KEYS:
        if os.environ.get(f"OIC_{k.upper()}"):
            cfg[k] = os.environ[f"OIC_{k.upper()}"]
    cfg.setdefault("base_url", DEFAULT_BASE)
    cfg.setdefault("instance", DEFAULT_INSTANCE)
    return cfg
