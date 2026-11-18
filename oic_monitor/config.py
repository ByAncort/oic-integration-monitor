"""Rutas de la app y configuracion de la conexion.

La app web NO lee la conexion de archivos ni de variables de entorno: cada usuario la guarda en su navegador
(ui/browser_store.py), asi el servidor no tiene credenciales.

oic_config.json (token_url, client_id, client_secret, scope, base_url, instance) es solo para la consola
(py -m oic_monitor); cualquier valor se puede sobrescribir con OIC_<CLAVE> (p.ej. OIC_CLIENT_SECRET).

OIC_DATA_DIR: carpeta donde la app guarda sus datos (inventarios, historial, .car descargados).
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
# Datos de la app (no credenciales): OIC_DATA_DIR en un servidor; en el .exe, por usuario fuera del .exe
if os.environ.get("OIC_DATA_DIR"):
    DATA_DIR = Path(os.environ["OIC_DATA_DIR"])
else:
    DATA_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "OIC-Monitor" if FROZEN else APP_DIR
CONFIG_FILE = APP_DIR / "oic_config.json"
CONFIG_KEYS = ("token_url", "client_id", "client_secret", "scope", "base_url", "instance")


def config_missing(cfg: dict) -> list:
    return [k for k in CONFIG_KEYS if not cfg.get(k)]


def load_config(path: Path = None) -> dict:
    """Consola: lee oic_config.json; las variables de entorno OIC_<CLAVE> lo sobrescriben."""
    path = Path(path) if path else CONFIG_FILE
    cfg = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    for k in CONFIG_KEYS:
        if os.environ.get(f"OIC_{k.upper()}"):
            cfg[k] = os.environ[f"OIC_{k.upper()}"]
    cfg.setdefault("base_url", DEFAULT_BASE)
    cfg.setdefault("instance", DEFAULT_INSTANCE)
    return cfg
