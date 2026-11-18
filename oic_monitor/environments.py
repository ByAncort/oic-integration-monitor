"""Ambientes OIC (DEV, IST, QA...). Los ambientes destino con sus credenciales se guardan en el navegador de cada
usuario (ui/browser_store.py), no en el servidor."""


def same_instance(a, b) -> bool:
    return (a.get("base_url", "").rstrip("/"), a.get("instance")) == (b.get("base_url", "").rstrip("/"), b.get("instance"))
