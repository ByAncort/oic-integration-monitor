"""Paso de despliegues a otro ambiente: lectura de los .car exportados (proyecto + despliegue)."""
import io
import json
import re
import zipfile
from pathlib import Path

_YAML_KEY = re.compile(r"^(id|code|name):\s*(.+?)\s*$", re.M)  # claves de primer nivel de project.yaml


def read_car(data: bytes, filename="") -> dict:
    """Del .car saca el proyecto (project/project.yaml) y sus despliegues (project/labels/<codigo>.json).
    Devuelve {"archivo", "proyecto", "nombre", "despliegues": [{"code", "name", "description", "integrations"}]}."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if "project/project.yaml" not in names:
            raise ValueError(f"{filename or 'archivo'}: no es un export de proyecto de OIC (falta project.yaml)")
        meta = {}
        for k, v in _YAML_KEY.findall(z.read("project/project.yaml").decode("utf-8", "replace")):
            meta.setdefault(k, v.strip("'\""))
        deps = [json.loads(z.read(n).decode("utf-8-sig"))
                for n in names if n.startswith("project/labels/") and n.endswith(".json")]
    pid = meta.get("id") or meta.get("code")
    if not pid:
        raise ValueError(f"{filename or 'archivo'}: project.yaml sin id de proyecto")
    return {"archivo": filename, "proyecto": pid, "nombre": meta.get("name") or pid,
            "despliegues": [{"code": d.get("code"), "name": d.get("name") or d.get("code"),
                             "description": d.get("description") or "",
                             "integrations": [{"code": i.get("code"), "version": i.get("version")}
                                              for i in d.get("integrations") or []]} for d in deps]}


def integrations_of(car: dict) -> list:
    """Integraciones de los despliegues del .car (sin repetir)."""
    seen, out = set(), []
    for d in car["despliegues"]:
        for i in d["integrations"]:
            if (i["code"], i["version"]) not in seen:
                seen.add((i["code"], i["version"]))
                out.append(i)
    return out


def cars_from_upload(filename, data: bytes) -> list:
    """Un .car o un .zip con varios .car (como el ZIP que genera la descarga) -> [(nombre, bytes)]."""
    if filename.lower().endswith(".car"):
        return [(filename, data)]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return [(Path(n).name, z.read(n)) for n in z.namelist() if n.lower().endswith(".car")]


def cars_from_folder(folder: Path) -> list:
    return [(p.name, p.read_bytes()) for p in sorted(folder.glob("*.car"))]
