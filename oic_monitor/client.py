"""Cliente de la API REST de OIC (/ic/api/integration/v1): proyectos, integraciones, despliegues y exports."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .auth import TokenProvider
from .errors import OicError, http_error_text


class OicClient:
    def __init__(self, base_url, instance, token: TokenProvider, page_size=16, debug_dir=None):
        self.api = f"{base_url.rstrip('/')}/ic/api/integration/v1"
        self.instance = instance
        self.token = token
        self.page_size = page_size
        self.debug_dir = debug_dir
        self._debug_n = 0

    @classmethod
    def from_config(cls, cfg: dict, **kw):
        if not cfg.get("base_url") or not cfg.get("instance"):
            raise OicError("Faltan base_url o instance (definelos en oic_config.json)")
        tp = TokenProvider(cfg.get("token_url"), cfg.get("client_id"), cfg.get("client_secret"), cfg.get("scope"))
        return cls(cfg["base_url"], cfg["instance"], tp, **kw)

    RETRIES = 5

    def _get(self, url):
        renewed = False
        for attempt in range(self.RETRIES):
            req = urllib.request.Request(url, headers={
                "Authorization": f"Bearer {self.token.get()}",
                "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.loads(r.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as e:
                if e.code == 401 and not renewed:  # token vencido/revocado: se pide uno nuevo una vez
                    self.token.get(force=True)
                    renewed = True
                    continue
                if e.code in (429, 500, 502, 503, 504) and attempt < self.RETRIES - 1:
                    time.sleep(2 ** attempt)
                    continue
                hint = (" - revisa que la aplicacion OAuth tenga rol ServiceDeveloper/ServiceAdministrator"
                        " en la instancia OIC y que el scope sea el correcto") if e.code in (401, 403) else ""
                raise OicError(f"{http_error_text(e)}{hint}\n  URL: {url.split('?')[0]}", e.code) from None
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
                # cortes de red transitorios (p.ej. WinError 10054): se reintenta con espera creciente
                if attempt < self.RETRIES - 1:
                    time.sleep(2 ** attempt)
                    continue
                raise OicError(f"Error de red tras {self.RETRIES} intentos: {e}\n  URL: {url.split('?')[0]}") from None
        if self.debug_dir:  # guarda las respuestas crudas para revisar que campos trae la API
            self._debug_n += 1
            name = re.sub(r"[^\w.-]+", "_", url.split("/v1/", 1)[-1])[:120]
            (self.debug_dir / f"{self._debug_n:04}_{name}.json").write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return data

    def paginate(self, path, **params):
        """Recorre offset/limit hasta que no lleguen items nuevos.
        No confia solo en hasMore: el servidor puede limitar el tamano de pagina."""
        offset, items, seen = 0, [], set()
        for _ in range(1000):
            q = {**params, "offset": offset, "limit": self.page_size,
                 "integrationInstance": self.instance}
            data = self._get(f"{self.api}/{path}?{urllib.parse.urlencode(q)}")
            page = data.get("items") or []
            new = [x for x in page if json.dumps(x.get("id") or x, sort_keys=True) not in seen]
            if not new:
                break
            seen.update(json.dumps(x.get("id") or x, sort_keys=True) for x in new)
            items.extend(new)
            offset += len(page)
            total = data.get("totalResults")
            if total is not None and offset >= int(total) and not data.get("hasMore"):
                break
        return items

    def projects(self):
        return self.paginate("projects")

    def ping(self) -> int:
        """Prueba token + API; devuelve el total de proyectos visibles."""
        q = urllib.parse.urlencode({"offset": 0, "limit": 1, "integrationInstance": self.instance})
        return int(self._get(f"{self.api}/projects?{q}").get("totalResults") or 0)

    def project_integrations(self, project_id):
        return self.paginate(f"projects/{quote(project_id)}/integrations", **{"return": "landing"})

    def integration_detail(self, project_id, integration_id):
        base = f"projects/{quote(project_id)}/" if project_id else ""
        q = urllib.parse.urlencode({"integrationInstance": self.instance})
        return self._get(f"{self.api}/{base}integrations/{quote(integration_id)}?{q}")

    def global_integrations(self):
        return self.paginate("integrations", **{"return": "landing"})

    def export_project(self, project_id) -> bytes:
        """Exporta el proyecto (.car, un zip). Es de solo lectura: no modifica nada en OIC."""
        p = str(project_id)
        url = f"{self.api}/projects/{quote(p)}/archive?integrationInstance={quote(self.instance)}"
        body = json.dumps({"name": p, "code": p, "type": "DEVELOPED"}).encode()
        for attempt in range(self.RETRIES):
            req = urllib.request.Request(url, data=body, method="POST", headers={
                "Authorization": f"Bearer {self.token.get()}",
                "Content-Type": "application/json", "Accept": "*/*"})
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code == 401 and attempt == 0:
                    self.token.get(force=True)
                    continue
                if e.code in (429, 500, 502, 503, 504) and attempt < self.RETRIES - 1:
                    time.sleep(2 ** attempt)
                    continue
                raise OicError(f"Export {p}: {http_error_text(e)}") from None
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
                if attempt < self.RETRIES - 1:
                    time.sleep(2 ** attempt)
                    continue
                raise OicError(f"Export {p}: error de red: {e}") from None


    # -------------------------------------------------------------- despliegues (deployments / labels)
    def _request(self, method, path, body=None, accept="application/json", headers=None, raw=None,
                 content_type=None):
        """Llamada generica con token, reintentos y errores legibles. Devuelve (status, headers, bytes).
        body se envia como JSON; raw (bytes) se envia tal cual con su content_type (p.ej. multipart)."""
        sep = "&" if "?" in path else "?"
        url = f"{self.api}/{path}{sep}integrationInstance={quote(self.instance)}"
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        renewed = False
        for attempt in range(self.RETRIES):
            h = {"Authorization": f"Bearer {self.token.get()}", "Accept": accept, "X-OCI-Splat-CSRF": "1",
                 **(headers or {})}
            if data is not None:
                h["Content-Type"] = content_type or "application/json"
            req = urllib.request.Request(url, data=data, method=method, headers=h)
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    return r.status, dict(r.headers), r.read()
            except urllib.error.HTTPError as e:
                if e.code == 401 and not renewed:
                    self.token.get(force=True)
                    renewed = True
                    continue
                if e.code in (429, 502, 503, 504) and attempt < self.RETRIES - 1:
                    time.sleep(2 ** attempt)
                    continue
                raise OicError(f"{method} {path.split('?')[0]}: {http_error_text(e)}", e.code) from None
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
                if attempt < self.RETRIES - 1:
                    time.sleep(2 ** attempt)
                    continue
                raise OicError(f"{method} {path.split('?')[0]}: error de red: {e}") from None

    def _get_or_none(self, path):
        """GET que devuelve None si el recurso no existe (404)."""
        try:
            return json.loads(self._request("GET", path)[2])
        except OicError as e:
            if e.status == 404:
                return None
            raise

    def deployments(self, project_id) -> list:
        return json.loads(self._request("GET", f"projects/{quote(project_id)}/deployments")[2]).get("items") or []

    def deployment(self, project_id, code):
        """Detalle del despliegue (incluye sus integraciones) o None si no existe."""
        return self._get_or_none(f"projects/{quote(project_id)}/deployments/{quote(code)}")

    @staticmethod
    def deployment_state(dep) -> dict:
        """Estado minimo de un despliegue para poder restaurarlo (deshacer)."""
        if not dep:
            return None
        return {"name": dep.get("name") or dep.get("code"), "description": dep.get("description") or "",
                "integrations": [{"code": i.get("code"), "version": i.get("version")}
                                 for i in dep.get("integrations") or []]}

    DEPLOYMENT_OTHERS = ("agents", "robots", "processes", "decisions", "b2btradingpartners")

    def save_deployment(self, project_id, code, name, integrations, description="") -> dict:
        """Crea el despliegue o, si ya existe, reemplaza su lista de integraciones y descripcion.
        integrations: [{"code": ..., "version": ...}]
        Devuelve {"accion": "creado"|"actualizado", "anterior": estado previo (None si no existia)}.
        Si ya existe, conserva sus otros artefactos (agents, robots, processes...): solo cambian las integraciones."""
        p = quote(project_id)
        before = self.deployment(project_id, code)
        body = {"name": name or code, "code": code, "description": description or "",
                "integrations": [{"code": i["code"], "version": i["version"]} for i in integrations],
                **{k: (before or {}).get(k) or [] for k in self.DEPLOYMENT_OTHERS}}
        if before is None:
            self._request("POST", f"projects/{p}/deployments", body)
            return {"accion": "creado", "anterior": None}
        self._request("POST", f"projects/{p}/deployments/{quote(code)}", body,
                      headers={"X-HTTP-Method-Override": "PATCH"})
        return {"accion": "actualizado", "anterior": self.deployment_state(before)}

    def delete_deployment(self, project_id, code) -> dict:
        """Elimina el despliegue; devuelve su estado previo (para poder deshacer) o None si no existia."""
        before = self.deployment(project_id, code)
        if before is not None:
            self._request("DELETE", f"projects/{quote(project_id)}/deployments/{quote(code)}", accept="*/*")
        return self.deployment_state(before)

    def restore_deployment(self, project_id, code, state):
        """Deja el despliegue como estaba: si no existia (state None) lo elimina; si no, lo recrea/actualiza."""
        if state is None:
            self.delete_deployment(project_id, code)
        else:
            self.save_deployment(project_id, code, state.get("name"), state.get("integrations") or [],
                                 state.get("description") or "")

    def export_deployment(self, project_id, code, project_name=None, timeout=600) -> tuple:
        """Exporta el proyecto filtrado por el despliegue (.car solo con sus integraciones).
        Flujo asincrono: POST archive -> poll workRequests -> GET archive?archiveName. Devuelve (nombre, bytes)."""
        p = quote(project_id)
        body = {"name": project_name or project_id, "code": project_id, "type": "DEVELOPED",
                "builtBy": "", "label": code}
        _, h, _ = self._request("POST", f"projects/{p}/archive?enableAsync=true", body, accept="*/*")
        wid = {k.lower(): v for k, v in h.items()}.get("oic-work-request-id")
        if not wid:
            raise OicError(f"Export {project_id}: OIC no devolvio oic-work-request-id")
        t0 = time.time()
        while True:
            wr = json.loads(self._request("GET", f"workRequests/{quote(wid)}")[2])
            if wr.get("status") == "SUCCEEDED":
                break
            if wr.get("status") in ("FAILED", "CANCELED", "CANCELLED"):
                raise OicError(f"Export {project_id}: {wr.get('status')} {wr.get('data') or wr.get('response')}")
            if time.time() - t0 > timeout:
                raise OicError(f"Export {project_id}: tiempo de espera agotado ({timeout}s)")
            time.sleep(2)
        data = wr.get("data") or {}
        obj = data.get("objectName")
        car = self._request("GET", f"projects/{p}/archive?archiveName={quote(obj)}", accept="*/*")[2]
        if car[:2] != b"PK":
            raise OicError(f"Export {project_id}: la descarga no es un archivo .car valido")
        return data.get("fileName") or f"{project_id}-{code}.car", car

    # -------------------------------------------------------------- paso a otro ambiente (import / activacion)
    def project(self, project_id):
        """Proyecto o None si no existe en esta instancia."""
        return self._get_or_none(f"projects/{quote(project_id)}")

    def project_connections(self, project_id) -> list:
        return self.paginate(f"projects/{quote(project_id)}/connections")

    def import_project(self, filename, car: bytes, replace=False):
        """Importa un proyecto exportado (.car). POST crea el proyecto y falla con 409 si ya existe.
        replace=True usa PUT sobre el mismo recurso para reemplazarlo (no documentado por Oracle para proyectos:
        si la instancia no lo acepta, OIC devuelve el error y se informa tal cual)."""
        boundary = f"----oicmonitor{uuid.uuid4().hex}"
        parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                 "Content-Type: application/octet-stream\r\n\r\n".encode() + car + b"\r\n",
                 f'--{boundary}\r\nContent-Disposition: form-data; name="type"\r\n\r\n'
                 "application/octet-stream\r\n".encode(),
                 f"--{boundary}--\r\n".encode()]
        self._request("PUT" if replace else "POST", "projects/archive", raw=b"".join(parts), accept="*/*",
                      content_type=f"multipart/form-data; boundary={boundary}")

    def set_integration_status(self, project_id, code, version, status="ACTIVATED"):
        """Activa (ACTIVATED) o desactiva (CONFIGURED) una integracion del proyecto.
        Devuelve False si ya estaba en ese estado (OIC responde 412)."""
        iid = quote(f"{code}|{version}")
        try:
            self._request("POST", f"projects/{quote(project_id)}/integrations/{iid}", {"status": status},
                          headers={"X-HTTP-Method-Override": "PATCH"})
            return True
        except OicError as e:
            if e.status == 412:
                return False
            raise

    def activation_errors(self, project_id, code, version) -> str:
        """Texto de los errores de activacion de una integracion ('' si no hay o no se pueden leer)."""
        iid = quote(f"{code}|{version}")
        try:
            data = json.loads(self._request("GET", f"projects/{quote(project_id)}/integrations/{iid}/activationErrors")[2])
        except OicError:
            return ""
        items = data.get("items") or data.get("errors") or ([data] if data else [])
        return "; ".join(str(first_text(x)) for x in items if first_text(x))[:500]


def first_text(x):
    if isinstance(x, dict):
        return x.get("message") or x.get("detail") or x.get("errorMessage") or x.get("title") or ""
    return x or ""


def quote(s):
    return urllib.parse.quote(str(s), safe="")
