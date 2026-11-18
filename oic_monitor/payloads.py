"""Payloads de ejemplo: se leen de los .jca de cada accion (trigger/invoke) dentro del export (.car) de un proyecto."""
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile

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
