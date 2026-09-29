# oic-integration-monitor

Inventario de integraciones de **Oracle Integration 3 (OIC)**: lista todos los proyectos y sus
integraciones con su detalle (trigger/invokes, conexiones, lookups, tracking) y los **payloads de
ejemplo** configurados en cada llamada. Incluye una vista web en Streamlit y un script de consola.

## Requisitos

- Python 3.9+
- Una Confidential App en el Identity Domain con *client credentials* y acceso a la instancia OIC
  (rol ServiceDeveloper o ServiceAdministrator).

```bash
py -m pip install -r requirements.txt
```

## Configuracion

Copia `oic_config.example.json` a `oic_config.json` y completa los datos. `oic_config.json` esta en
`.gitignore` y nunca debe subirse. Cualquier valor se puede sobrescribir con variables de entorno
`OIC_<CLAVE>` (por ejemplo `OIC_CLIENT_SECRET`).

| Clave | Descripcion |
|---|---|
| `token_url` | Endpoint OAuth del Identity Domain (`.../oauth2/v1/token`) |
| `client_id` / `client_secret` | Credenciales de la Confidential App |
| `scope` | Scope de la instancia OIC (`https://<guid>.integration.<region>.ocp.oraclecloud.com:443/ic/api/`) |
| `base_url` | URL de diseno (`https://design.integration.<region>.ocp.oraclecloud.com`) |
| `instance` | Nombre de la instancia (`integrationInstance`) |

## Uso

### Vista web (Streamlit)

```bash
py -m streamlit run app_oic.py
```

Pulsa **Cargar desde OIC**. El resultado se guarda localmente y se puede reabrir con
**Abrir ultimo resultado guardado** sin volver a consultar OIC.

- Filtros por texto, proyecto, estado, patron y conexion.
- Detalle por integracion: endpoints, conexiones, dependencias, tracking, JSON completo.
- Pestana **Payloads**: request/response de ejemplo de cada trigger e invoke.
- Vistas por proyecto y por conexion, y exportacion a CSV.

### Consola

```bash
py oic_integraciones.py --sin-proyecto --payloads
```

Genera `oic_integraciones_<fecha>.csv`, `.html`, `_detalle.json` y `_payloads.json`
(ver `py oic_integraciones.py -h`).

## Como obtiene los datos

| Dato | API |
|---|---|
| Proyectos | `GET /ic/api/integration/v1/projects` |
| Integraciones de un proyecto | `GET /projects/{id}/integrations` |
| Detalle de una integracion | `GET /projects/{id}/integrations/{code\|version}` |
| Payloads de ejemplo | `POST /projects/{id}/archive` (export, solo lectura) y lectura de los `.jca` |

Las integraciones que no pertenecen a un proyecto no tienen payloads: el export individual requiere
el feature `oic.console.export_intg_from_project`.

## Datos sensibles

Los archivos generados (`oic_snapshot_*.json`, CSV, JSON, HTML) contienen informacion del cliente y
estan excluidos por `.gitignore`.
