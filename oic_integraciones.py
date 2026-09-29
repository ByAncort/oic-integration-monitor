"""
Lista todos los proyectos de OIC (Oracle Integration 3) y sus integraciones.
Genera un CSV y una vista HTML interactiva (filtros, busqueda, orden).

Autenticacion: OAuth2 client_credentials. Los datos van en oic_config.json (junto a este script):
  token_url, client_id, client_secret, scope, base_url, instance
(cualquiera se puede sobrescribir con variables de entorno OIC_<CLAVE>, p.ej. OIC_CLIENT_SECRET).

Uso:
  py oic_integraciones.py            (opciones: py oic_integraciones.py -h)

Solo usa la libreria estandar de Python (3.8+).
"""
import argparse
import base64
import csv
import html
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

DEFAULT_BASE = "https://design.integration.sa-santiago-1.ocp.oraclecloud.com"
DEFAULT_INSTANCE = ""  # se define en oic_config.json


FROZEN = getattr(sys, "frozen", False)  # empaquetado con PyInstaller
# Carpeta de la app: junto al .exe si esta empaquetado, si no junto a este .py
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).parent
# Datos del usuario (config guardada desde la app, snapshots): fuera del .exe para poder compartirlo limpio
DATA_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "OIC-Monitor" if FROZEN else APP_DIR
CONFIG_FILE = APP_DIR / "oic_config.json"
USER_CONFIG_FILE = DATA_DIR / "oic_config.json"
CONFIG_KEYS = ("token_url", "client_id", "client_secret", "scope", "base_url", "instance")


class OicError(Exception):
    """Error de autenticacion o de la API de OIC, con un mensaje legible."""


def find_config() -> Path:
    """oic_config.json junto al .exe/.py; si no hay, el guardado por el usuario en DATA_DIR."""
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


def _http_error_text(e: urllib.error.HTTPError) -> str:
    try:
        body = e.read().decode("utf-8", "replace")
        j = json.loads(body)
        body = j.get("error_description") or j.get("detail") or j.get("title") or j.get("error") or body
    except Exception:
        pass
    return f"HTTP {e.code}: {str(body)[:300]}"


class TokenProvider:
    """OAuth2 client_credentials contra IDCS / Identity Domain. Renueva el token antes de que expire."""

    def __init__(self, token_url, client_id, client_secret, scope):
        missing = [n for n, v in (("token_url", token_url), ("client_id", client_id),
                                  ("client_secret", client_secret), ("scope", scope)) if not v]
        if missing:
            raise OicError(f"Faltan datos de OAuth: {', '.join(missing)}")
        self.token_url, self.scope = token_url, scope
        self._basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
        self._token, self._expires = None, 0.0
        self._lock = threading.Lock()

    def get(self, force=False) -> str:
        with self._lock:
            if force or not self._token or time.time() > self._expires - 120:
                body = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": self.scope}).encode()
                req = urllib.request.Request(self.token_url, data=body, method="POST", headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Authorization": f"Basic {self._basic}",
                    "Accept": "application/json"})
                try:
                    with urllib.request.urlopen(req, timeout=60) as r:
                        data = json.loads(r.read().decode("utf-8"))
                except urllib.error.HTTPError as e:
                    raise OicError(f"No se pudo obtener el token OAuth ({_http_error_text(e)}). "
                                   "Revisa Client ID, Client Secret y Scope.") from None
                except (urllib.error.URLError, OSError) as e:
                    raise OicError(f"No se pudo contactar el servidor de tokens ({self.token_url}). "
                                   f"Revisa la Token URL y tu conexion/VPN. Detalle: {e}") from None
                self._token = data["access_token"]
                self._expires = time.time() + int(data.get("expires_in", 3600))
            return self._token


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
                raise OicError(f"{_http_error_text(e)}{hint}\n  URL: {url.split('?')[0]}") from None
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
                raise OicError(f"Export {p}: {_http_error_text(e)}") from None
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
                if attempt < self.RETRIES - 1:
                    time.sleep(2 ** attempt)
                    continue
                raise OicError(f"Export {p}: error de red: {e}") from None


def quote(s):
    return urllib.parse.quote(str(s), safe="")


# ------------------------------------------------------------------ payloads de ejemplo (desde el export)
# Propiedades del .jca de cada accion (trigger/invoke) que interesan; el resto se ignora.
JCA_FIELDS = {
    "HttpVerb": "verbo", "ResourceURI": "recurso", "QueryParameters": "query_params",
    "RequestMediaType": "request_media", "ResponseMediaType": "response_media",
    "RequestSample": "request_sample", "ResponseSample": "response_sample",
    "EventTypeName": "evento", "EventTypeJsonSample": "event_sample",
    "targetService": "soap_servicio", "targetPort": "soap_puerto", "targetOperation": "operacion",
    "endpointWSDLURL": "wsdl", "operationPath": "operation_path", "Operation": "operacion_adapter",
    "isRequestJsonSchema": "request_es_schema", "isResponseJsonSchema": "response_es_schema",
}
_INT_DIR = re.compile(r"^project/integrations/(.+)_(\d{2}\.\d{2}\.\d{4})/resources/(.+)\.jca$")


def pretty_sample(s: str) -> str:
    try:
        return json.dumps(json.loads(s), indent=2, ensure_ascii=False)
    except Exception:
        return s.strip()


def extract_payloads(car_bytes: bytes) -> dict:
    """Del export de un proyecto saca, por integracion ('CODE|VERSION'), la configuracion de cada accion:
    verbo, recurso, media types y los payloads de ejemplo (RequestSample/ResponseSample/evento)."""
    import io
    import xml.etree.ElementTree as ET
    import zipfile

    out = {}
    with zipfile.ZipFile(io.BytesIO(car_bytes)) as z:
        for n in z.namelist():
            m = _INT_DIR.match(n)
            if not m:
                continue
            code, version, rest = m.groups()
            try:
                root = ET.fromstring(z.read(n))
            except ET.ParseError:
                continue
            props = {p.get("name"): p.get("value") for p in root.iter() if p.tag.endswith("property")}
            a = {"accion": re.sub(r"_(REQUEST|RESPONSE)$", "", rest.rsplit("/", 1)[-1]),
                 "adaptador": root.get("adapter", ""),
                 "direccion": ("trigger" if "/outbound_" in n else "invoke" if "/inbound_" in n else "interna")}
            for k, v in JCA_FIELDS.items():
                if props.get(k) not in (None, ""):
                    a[v] = pretty_sample(props[k]) if k.endswith("Sample") else props[k]
            conn = re.match(r"%%(.+)_connectionUrl$", props.get("connectionUrl") or "")
            if conn:
                a["conexion"] = conn.group(1)
            out.setdefault(f"{code}|{version}", []).append(a)
    for acts in out.values():  # triggers primero, luego invokes
        acts.sort(key=lambda a: ({"trigger": 0, "invoke": 1}.get(a["direccion"], 2), a["accion"]))
    return out


def first(d, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return ""


def compact(obj):
    """Quita los 'links' (HATEOAS) de la respuesta para guardar solo el contenido util."""
    if isinstance(obj, dict):
        return {k: compact(v) for k, v in obj.items() if k != "links"}
    if isinstance(obj, list):
        return [compact(v) for v in obj]
    return obj


def _names(items, key="name"):
    return "; ".join(str(first(x, key, "id", "code")) for x in items or [] if isinstance(x, dict))


def endpoints(i, role):
    """Endpoints (actions) del flujo por rol: SOURCE = trigger, TARGET = invoke."""
    return [f"{e.get('name', '')} [{(e.get('connection') or {}).get('id', '')}]"
            for e in i.get("endPoints") or [] if e.get("role") == role]


def to_row(project, i, project_name=""):
    deps = i.get("dependencies") or {}
    conns = deps.get("connections") or []
    return {
        "proyecto": project,
        "proyecto_nombre": project_name,
        "codigo": i.get("code", ""),
        "version": i.get("version", ""),
        "nombre": first(i, "name", "displayName", "code"),
        "descripcion": str(first(i, "description", "desc")).strip(),
        "estado": i.get("status", ""),
        "activacion": i.get("activationStatus", ""),
        "patron": first(i, "patternDescription", "pattern"),
        "estilo": first(i, "styleDescription", "style"),
        "alcance": i.get("scope", ""),
        "trigger": "; ".join(endpoints(i, "SOURCE")),
        "invokes": "; ".join(endpoints(i, "TARGET")),
        "conexiones": "; ".join(f"{c.get('id', '')} ({c.get('type', '')}, {c.get('role', '')})".replace(" (, )", "")
                                for c in conns),
        "lookups": _names(deps.get("lookups")),
        "librerias": _names(deps.get("libraries")),
        "certificados": _names(deps.get("certificates")),
        "programada": i.get("scheduleDefinedFlag", ""),
        "tracking": _names([v for v in i.get("trackingVariables") or [] if v.get("xpath")]),  # solo las configuradas
        "trazas": i.get("tracingEnabledFlag", ""),
        "trazas_payload": i.get("payloadTracingEnabledFlag", ""),
        "endpoint_uri": i.get("endPointURI", ""),
        "smart_tags": i.get("smartTags", ""),
        "keywords": i.get("keywords", ""),
        "completitud": i.get("percentageComplete", ""),
        "bloqueada": i.get("lockedFlag", ""),
        "creado": i.get("created", ""),
        "creado_por": i.get("createdBy", ""),
        "ultima_modificacion": i.get("lastUpdated", ""),
        "modificado_por": i.get("lastUpdatedBy", ""),
        "id": i.get("id", ""),
    }


HTML_TEMPLATE = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Integraciones OIC</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--fg:#1d2330;--muted:#667085;--line:#e4e7ec;--accent:#c74634;
--ok:#12805c;--okbg:#e3f5ec;--warn:#9a6700;--warnbg:#fff4d6;--err:#b42318;--errbg:#fde8e7;--neu:#475467;--neubg:#eef0f3}
@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#171a21;--fg:#e6e8ec;--muted:#98a2b3;--line:#2a2f3a;
--okbg:#0f2e22;--ok:#5fd4a4;--warnbg:#33290c;--warn:#f0c14b;--errbg:#3a1614;--err:#ff8a80;--neubg:#232833;--neu:#b8c0cc}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:20px 24px 8px}h1{margin:0;font-size:22px}header p{margin:4px 0 0;color:var(--muted)}
.wrap{padding:0 24px 32px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:16px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.kpi b{display:block;font-size:24px}.kpi span{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.grid{display:grid;grid-template-columns:280px 1fr;gap:16px;align-items:start}
@media (max-width:900px){.grid{grid-template-columns:1fr}}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.panel h2{font-size:13px;margin:0;padding:10px 14px;border-bottom:1px solid var(--line);color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
.plist{max-height:70vh;overflow:auto}
.plist button{all:unset;display:flex;justify-content:space-between;gap:8px;width:100%;padding:7px 14px;cursor:pointer;box-sizing:border-box}
.plist button:hover{background:var(--neubg)}.plist button.on{background:var(--neubg);font-weight:600;box-shadow:inset 3px 0 var(--accent)}
.plist small{color:var(--muted)}
.bar{display:flex;flex-wrap:wrap;gap:8px;padding:10px 14px;border-bottom:1px solid var(--line)}
input,select{background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:7px 9px;font:inherit}
input{flex:1;min-width:200px}
.tw{overflow:auto;max-height:70vh}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--line);white-space:nowrap}
th{position:sticky;top:0;background:var(--card);cursor:pointer;user-select:none;font-size:12px;color:var(--muted)}
th:hover{color:var(--fg)}td.n{white-space:normal;min-width:260px;max-width:520px}
td.n b{display:block;font-weight:600}td.n .d{color:var(--muted);font-size:12.5px;margin-top:2px}
td.n .d.none{font-style:italic;opacity:.6}
.pdesc{padding:10px 14px;border-bottom:1px solid var(--line);font-size:13px}.pdesc:empty{display:none}
.pdesc b{display:block}.pdesc span{color:var(--muted)}
tr:hover td{background:var(--neubg)}
.pill{display:inline-block;padding:2px 8px;border-radius:99px;font-size:12px;font-weight:600;background:var(--neubg);color:var(--neu)}
.ACTIVATED{background:var(--okbg);color:var(--ok)}.CONFIGURED{background:var(--warnbg);color:var(--warn)}
.FAILEDACTIVATION,.FAILED{background:var(--errbg);color:var(--err)}
.mut{color:var(--muted);font-size:12px}.cnt{padding:8px 14px;color:var(--muted);font-size:12px}
</style></head><body>
<header><h1>Integraciones OIC</h1><p>Instancia <b>__INSTANCE__</b> · generado __DATE__</p></header>
<div class="wrap">
<div class="kpis" id="kpis"></div>
<div class="grid">
 <div class="panel"><h2>Proyectos</h2><div class="plist" id="plist"></div></div>
 <div class="panel">
  <div class="bar">
   <input id="q" placeholder="Buscar por nombre, codigo, conexion, usuario...">
   <select id="st"><option value="">Todos los estados</option></select>
   <select id="pt"><option value="">Todos los patrones</option></select>
  </div>
  <div class="pdesc" id="pdesc"></div>
  <div class="cnt" id="cnt"></div>
  <div class="tw"><table><thead><tr>
   <th data-k="proyecto">Proyecto</th><th data-k="nombre">Nombre / Descripcion</th><th data-k="codigo">Codigo</th>
   <th data-k="version">Version</th><th data-k="estado">Estado</th><th data-k="patron">Patron</th>
   <th data-k="conexiones">Conexiones</th><th data-k="ultima_modificacion">Ult. modificacion</th><th data-k="modificado_por">Por</th>
  </tr></thead><tbody id="tb"></tbody></table></div>
 </div>
</div></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let proj='',sortK='proyecto',sortDir=1;
const count=(arr,k)=>arr.reduce((m,r)=>(m[r[k]]=(m[r[k]]||0)+1,m),{});
const byStatus=count(D.rows,'estado'),byProj=count(D.rows,'proyecto');
$('kpis').innerHTML=[['Proyectos',D.projects.length],['Integraciones',D.rows.length],
 ...Object.entries(byStatus).sort((a,b)=>b[1]-a[1])].map(([k,v])=>`<div class="kpi"><span>${esc(k||'(sin estado)')}</span><b>${v}</b></div>`).join('');
for(const [sel,k] of [['st','estado'],['pt','patron']])
 Object.keys(count(D.rows,k)).filter(Boolean).sort().forEach(v=>$(sel).insertAdjacentHTML('beforeend',`<option>${esc(v)}</option>`));
const P=Object.fromEntries(D.projects.map(p=>[p.id,p]));
function renderProjects(){
 const all=[['',D.rows.length,'Todos'],...D.projects.map(p=>[p.id,byProj[p.id]||0,p.name||p.id])];
 if(byProj['(sin proyecto)']&&!P['(sin proyecto)'])all.push(['(sin proyecto)',byProj['(sin proyecto)'],'(sin proyecto)']);
 $('plist').innerHTML=all.map(([id,n,l])=>`<button data-p="${esc(id)}" class="${id===proj?'on':''}" title="${esc(id)}"><span>${esc(l)}</span><small>${n}</small></button>`).join('');
 const p=P[proj];
 $('pdesc').innerHTML=p?`<b>${esc(p.name||p.id)}</b><span>${esc(p.description||'Sin descripcion')}</span>`:'';
}
$('plist').onclick=e=>{const b=e.target.closest('button');if(!b)return;proj=b.dataset.p;renderProjects();render();};
document.querySelectorAll('th').forEach(th=>th.onclick=()=>{const k=th.dataset.k;sortDir=k===sortK?-sortDir:1;sortK=k;render();});
['q','st','pt'].forEach(id=>$(id).addEventListener('input',render));
function render(){
 const q=$('q').value.toLowerCase().trim(),st=$('st').value,pt=$('pt').value;
 const rows=D.rows.filter(r=>(!proj||r.proyecto===proj)&&(!st||r.estado===st)&&(!pt||r.patron===pt)&&
  (!q||Object.values(r).join(' ').toLowerCase().includes(q)))
  .sort((a,b)=>String(a[sortK]).localeCompare(String(b[sortK]),'es',{numeric:true})*sortDir);
 $('cnt').textContent=`${rows.length} de ${D.rows.length} integraciones`;
 $('tb').innerHTML=rows.map(r=>`<tr><td>${esc(r.proyecto)}</td><td class="n"><b>${esc(r.nombre)}</b><div class="d ${r.descripcion?'':'none'}">${esc(r.descripcion||'Sin descripcion')}</div></td>
  <td class="mut">${esc(r.codigo)}</td><td>${esc(r.version)}</td><td><span class="pill ${esc(r.estado)}">${esc(r.estado)}</span></td>
  <td>${esc(r.patron)}</td><td class="mut">${esc(r.conexiones)}</td><td class="mut">${esc(String(r.ultima_modificacion).replace('T',' ').slice(0,16))}</td>
  <td class="mut">${esc(r.modificado_por)}</td></tr>`).join('');
 document.querySelectorAll('th').forEach(th=>th.textContent=th.textContent.replace(/ [▲▼]$/,'')+(th.dataset.k===sortK?(sortDir>0?' ▲':' ▼'):''));
}
renderProjects();render();
</script></body></html>"""


def write_html(path: Path, instance, projects, rows):
    data = json.dumps({"projects": projects, "rows": rows}, ensure_ascii=False).replace("</", "<\\/")
    out = (HTML_TEMPLATE.replace("__INSTANCE__", html.escape(instance))
           .replace("__DATE__", datetime.now().strftime("%Y-%m-%d %H:%M"))
           .replace("__DATA__", data))
    path.write_text(out, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Lista proyectos e integraciones de OIC")
    ap.add_argument("--config", help="archivo JSON con credenciales OAuth (por defecto oic_config.json junto al programa)")
    ap.add_argument("--base-url", help="sobrescribe base_url del config")
    ap.add_argument("--instancia", help="sobrescribe instance del config")
    ap.add_argument("--salida", default=f"oic_integraciones_{datetime.now():%Y%m%d_%H%M}",
                    help="nombre base de los archivos de salida (.csv y .html)")
    ap.add_argument("--page-size", type=int, default=16,
                    help="tamano de pagina (la UI de OIC usa 16)")
    ap.add_argument("--sin-proyecto", action="store_true",
                    help="incluir tambien integraciones que no estan en ningun proyecto")
    ap.add_argument("--sin-detalle", action="store_true",
                    help="no consultar el detalle de cada integracion (mas rapido, sin descripcion/conexiones/endpoints)")
    ap.add_argument("--hilos", type=int, default=4, help="consultas de detalle en paralelo")
    ap.add_argument("--payloads", action="store_true",
                    help="exportar cada proyecto y guardar los request/response de ejemplo en <salida>_payloads.json")
    ap.add_argument("--debug", action="store_true",
                    help="guardar las respuestas JSON crudas en la carpeta oic_debug/")
    ap.add_argument("--no-abrir", action="store_true", help="no abrir la vista en el navegador")
    args = ap.parse_args()

    debug_dir = None
    if args.debug:
        debug_dir = Path("oic_debug")
        debug_dir.mkdir(exist_ok=True)
    cfg = load_config(args.config)
    cfg["base_url"] = args.base_url or cfg["base_url"]
    cfg["instance"] = args.instancia or cfg["instance"]
    args.instancia = cfg["instance"]
    try:
        client = OicClient.from_config(cfg, page_size=args.page_size, debug_dir=debug_dir)
        print("Obteniendo token OAuth ...")
        client.token.get()
        print(f"Obteniendo proyectos de {args.instancia} ...")
        projects = client.projects()
    except OicError as e:
        sys.exit(f"ERROR: {e}")
    print(f"  {len(projects)} proyectos")

    # (proyecto_id, integracion cruda) para poder completar con el detalle despues
    found, project_meta = [], []
    for p in projects:
        pid = first(p, "id", "code", "name")
        project_meta.append({"id": pid, "name": first(p, "name", "displayName", "id"),
                             "description": first(p, "description", "desc")})
        try:
            ints = client.project_integrations(pid)
            print(f"  [{pid}] {len(ints)} integraciones")
            found.extend((pid, i) for i in ints)
        except Exception as e:  # un proyecto con error no detiene el resto
            print(f"  [{pid}] ERROR: {e}")

    if args.sin_proyecto:
        print("Obteniendo integraciones fuera de proyectos ...")
        try:
            glob = client.global_integrations()
        except OicError as e:
            print(f"  ERROR: {e}")
            glob = []
        print(f"  {len(glob)} integraciones")
        found.extend(("(sin proyecto)", i) for i in glob)

    # Detalle completo de cada integracion: trigger/invokes, conexiones, lookups, tracking, etc.
    pending = [k for k, (_, i) in enumerate(found) if i.get("id")]
    if pending and not args.sin_detalle:
        print(f"Consultando detalle de {len(pending)} integraciones ...")

        def fetch(k):
            pid, i = found[k]
            try:
                d = client.integration_detail(None if pid == "(sin proyecto)" else pid, i["id"])
                return k, {**i, **compact(d)}
            except Exception as e:
                print(f"  [{pid}] {i.get('id')}: {e}")
                return k, i

        with ThreadPoolExecutor(max_workers=args.hilos) as ex:
            for n, (k, merged) in enumerate(ex.map(fetch, pending), 1):
                found[k] = (found[k][0], merged)
                if n % 50 == 0:
                    print(f"  {n}/{len(pending)}")

    names = {m["id"]: m["name"] for m in project_meta}
    rows = [to_row(pid, i, names.get(pid, pid)) for pid, i in found]
    sin_desc = sum(1 for r in rows if not r["descripcion"])

    if args.payloads:
        print(f"Exportando {len(project_meta)} proyectos para obtener payloads de ejemplo ...")
        payloads = {}
        for n, m in enumerate(project_meta, 1):
            try:
                for iid, acts in extract_payloads(client.export_project(m["id"])).items():
                    payloads[f"{m['id']}||{iid}"] = acts
            except Exception as e:
                print(f"  [{m['id']}] ERROR: {e}")
            if n % 10 == 0:
                print(f"  {n}/{len(project_meta)}")
        pay_path = Path(args.salida + "_payloads.json")
        pay_path.write_text(json.dumps(payloads, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  {sum(len(v) for v in payloads.values())} acciones -> {pay_path.resolve()}")

    json_path = Path(args.salida + "_detalle.json")  # respuesta completa de OIC por integracion
    json_path.write_text(json.dumps([{"proyecto": pid, **i} for pid, i in found], ensure_ascii=False, indent=1),
                         encoding="utf-8")
    csv_path, html_path = Path(args.salida + ".csv"), Path(args.salida + ".html")
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel lee bien los acentos
        w = csv.DictWriter(f, fieldnames=list(to_row("", {}).keys()), delimiter=";")
        w.writeheader()
        w.writerows(rows)
    write_html(html_path, args.instancia, project_meta, rows)

    print(f"\nTotal: {len(rows)} integraciones en {len(projects)} proyectos"
          f" ({sin_desc} sin descripcion en OIC)")
    print(f"  CSV:   {csv_path.resolve()}")
    print(f"  JSON:  {json_path.resolve()}")
    print(f"  Vista: {html_path.resolve()}")
    if not args.no_abrir:
        webbrowser.open(html_path.resolve().as_uri())


if __name__ == "__main__":
    code = 0
    try:
        main()
    except SystemExit as e:
        code = e.code
        if isinstance(code, str):  # mensaje de error de sys.exit("...")
            print(code)
            code = 1
    finally:
        # con doble clic en el .exe la ventana se cerraria sin dejar leer el resultado
        if getattr(sys, "frozen", False) and len(sys.argv) == 1 and sys.stdin and sys.stdin.isatty():
            input("\nPresiona Enter para cerrar...")
    sys.exit(code)
