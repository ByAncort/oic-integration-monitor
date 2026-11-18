"""Ambientes destino guardados (DEV, IST, QA...): cada uno con su conexion OIC completa.
Se guardan en ambientes.json junto a la configuracion (contiene client_secret: no se sube a git)."""
from .config import CONFIG_KEYS, DATA_DIR
from .storage import read_json, write_json

ENVS_FILE = DATA_DIR / "ambientes.json"


def load_envs() -> dict:
    return read_json(ENVS_FILE, {})


def save_env(name, cfg):
    envs = load_envs()
    envs[name] = {k: (cfg.get(k) or "").strip() for k in CONFIG_KEYS}
    write_json(ENVS_FILE, envs)


def delete_env(name):
    envs = load_envs()
    envs.pop(name, None)
    write_json(ENVS_FILE, envs)


def same_instance(a, b) -> bool:
    return (a.get("base_url", "").rstrip("/"), a.get("instance")) == (b.get("base_url", "").rstrip("/"), b.get("instance"))
