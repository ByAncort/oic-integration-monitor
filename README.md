# oic-integration-monitor

Inventario de integraciones de **Oracle Integration 3 (OIC)**: lista todos los proyectos y sus
integraciones con su detalle (trigger/invokes, conexiones, lookups, tracking) y los **payloads de
ejemplo** configurados en cada llamada, y **descarga los despliegues** ya armados en OIC (un `.car` por
proyecto). Incluye una vista web en Streamlit y un comando de consola.

## Estructura

```
app.py                      entrada de la app Streamlit
run_app.py                  lanzador del ejecutable (PyInstaller)
build_exe.bat               genera dist\OIC-Monitor.exe
Dockerfile                  imagen para un servidor (ver Desplegar en un servidor)
docker-compose.yml          levanta la imagen con un volumen para los datos
oic_monitor/                codigo de la aplicacion
  config.py                 rutas de la app (OIC_DATA_DIR) y oic_config.json de la consola
  errors.py                 OicError y errores HTTP legibles
  auth.py                   token OAuth2 client_credentials
  client.py                 cliente de la API REST de OIC
  inventory.py              integraciones -> filas del inventario
  payloads.py               payloads de ejemplo desde el export (.car)
  deployments.py            versiones a usar en un despliegue
  migration.py              lectura de los .car para pasarlos a otro ambiente
  environments.py           comparacion de ambientes OIC
  storage.py                snapshots, historial y descargas (sin credenciales)
  report.py                 vista HTML del inventario (consola)
  cli.py / __main__.py      inventario por consola (py -m oic_monitor)
  ui/                       app Streamlit
    app.py                  arma la pagina (configuracion, barra lateral, pestanas)
    setup.py                pantalla de configuracion
    browser_store.py        conexion y ambientes guardados en el navegador (cookies)
    sidebar.py              barra lateral
    loader.py               carga del inventario desde OIC
    inventory.py            pestana Inventario
    compare.py              pestana Comparar ambientes
    environments.py         alta / edicion de ambientes
    deployments.py          pestana Despliegues
    migration.py            vista Pasar a otro ambiente
    history.py              historial y deshacer
```

`oic_monitor/` (salvo `ui/`) no depende de Streamlit: se puede usar desde scripts o la consola.

## Requisitos

- Python 3.10+
- Una Confidential App en el Identity Domain con *client credentials* y acceso a la instancia OIC
  (rol ServiceDeveloper o ServiceAdministrator).

```bash
py -m pip install -r requirements.txt
```

## Configuracion

**App web**: la conexion la ingresa cada usuario en la pantalla de **Configuracion** (o importa un
`oic_config.json`) y queda guardada **en su navegador**, como cookie. El servidor no guarda credenciales:
solo las tiene en memoria mientras dura la sesion. La app web no lee `oic_config.json` ni variables
`OIC_*` del servidor.

- Cookies: `oic_cfg` (conexion de origen) y una `oic_env_<hash>` por ambiente destino. Duran 90 dias,
  son `SameSite=Strict`, `Secure` cuando la app se sirve por HTTPS y llevan el path de la app.
- Al abrir la pagina se prueba la conexion guardada contra OIC antes de entrar: solo quien tiene
  credenciales validas de una instancia ve los datos que la app guardo para esa instancia.
- **Recordar en este navegador** desmarcado: la conexion queda solo en la sesion (se pierde al recargar).
- **Borrar de este navegador** (barra lateral): elimina la conexion y los ambientes destino guardados.
- Cualquiera con acceso al perfil del navegador puede leer la cookie (incluye el client secret): en un
  equipo compartido no marques **Recordar** o usa **Borrar de este navegador** al terminar.

**Consola** (`py -m oic_monitor`): copia `oic_config.example.json` a `oic_config.json` y completa los
datos. `oic_config.json` esta en `.gitignore` y nunca debe subirse. Cualquier valor se puede
sobrescribir con variables de entorno `OIC_<CLAVE>` (por ejemplo `OIC_CLIENT_SECRET`).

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
py -m streamlit run app.py
```

Pulsa **Cargar desde OIC**. El resultado se guarda localmente y se puede reabrir con
**Abrir ultimo resultado guardado** sin volver a consultar OIC.

- Filtros por texto, proyecto, estado, patron y conexion.
- Detalle por integracion: endpoints, conexiones, dependencias, tracking, JSON completo.
- Pestana **Payloads**: request/response de ejemplo de cada trigger e invoke.
- Vistas por proyecto y por conexion, y exportacion a CSV.

Pestana **Comparar ambientes**: compara las versiones activas de cada integracion (mismo proyecto y codigo)
entre dos instancias OIC. Solo lectura.

1. **Agregar o editar una conexion**: se registra el otro ambiente (p.ej. IST) con su URL, instancia y
   Confidential App. Queda en el navegador y es la misma lista de **Pasar a otro ambiente**.
2. Elige **Ambiente A** y **Ambiente B** y pulsa **Comparar**. A y B pueden ser la misma instancia (prueba).
3. El resultado indica si la version activa es igual, mas nueva en A o en B, o si solo esta activa en uno
   (y si en el otro existe sin activar o no existe). Si hay varias versiones activas (01.x y 02.x) se comparan
   todas. Se puede filtrar y exportar a CSV.

La comparacion es por numero de version: dos ambientes con la misma version pueden tener contenido distinto.

Pestana **Despliegues**: descarga los despliegues armados a mano en OIC (por defecto
`ENTELONE_DEV1_IST_P2P_V1`).

1. **Buscar en proyectos** encuentra los proyectos que tienen ese despliegue.
2. De cada integracion del despliegue (no cambia cuales son) se usa la ultima version activa o, si no
   hay ninguna activa, la ultima version. Si alguna difiere, se puede actualizar el despliegue en OIC
   antes de descargar (queda en **Historial** y se puede deshacer).
3. **Descargar** exporta el `.car` de cada proyecto: ZIP con todos y copia en
   `despliegues/<instancia>/<codigo>_<fecha>/`.

Vista **Pasar a otro ambiente**: importa esos `.car` en otra instancia OIC y activa las integraciones.

1. **Ambiente destino**: se registra una vez (URL, instancia y Confidential App de ese ambiente) y queda
   guardado en el navegador (cookie), como la conexion de origen.
2. **Archivos**: una descarga anterior de la instancia de origen (`despliegues/<instancia>/`) o archivos
   `.car` / `.zip` subidos.
3. **Revisar destino** (solo lectura): si cada proyecto ya existe y que conexiones no estan configuradas.
4. **Pasar**: importa cada proyecto y activa las integraciones de su despliegue (las ya activas se dejan
   como estan). Si el proyecto ya existe en destino se omite, salvo que se marque **Reemplazar**.
   El resultado queda en **Historial**.

Notas: los proyectos nuevos llegan con sus conexiones sin credenciales; hay que configurarlas en destino
para que las integraciones se puedan activar (las que fallan se listan con su error). Oracle no documenta
el reemplazo de un proyecto existente por API: la app usa `PUT /projects/archive` y, si la instancia no lo
acepta, informa el error.

### Consola

```bash
py -m oic_monitor --sin-proyecto --payloads
```

Genera `oic_integraciones_<fecha>.csv`, `.html`, `_detalle.json` y `_payloads.json`
(ver `py -m oic_monitor -h`).

## Ejecutable para compartir (OIC-Monitor.exe)

`OIC-Monitor.exe` es la app completa en un solo archivo (~85 MB), **sin credenciales dentro**.
Para usarlo basta con compartir el `.exe`.

### Generar el exe

Requisito: Python instalado (comando `py`). No hace falta instalar nada mas a mano.

1. **Cierra** `OIC-Monitor.exe` si esta abierto (si esta en uso no se puede sobrescribir y el build falla).
2. Abre una terminal en la carpeta del proyecto y ejecuta:

   ```bash
   build_exe.bat
   ```

3. Espera el mensaje `Listo: dist\OIC-Monitor.exe` (tarda ~2 minutos).
4. El ejecutable queda en `dist\OIC-Monitor.exe`.

`build_exe.bat` instala/actualiza las dependencias (`requirements.txt` + `pyinstaller`) y empaqueta
con PyInstaller usando `run_app.py` como punto de entrada, que levanta Streamlit con `app.py`.

**Si cambias el codigo** solo vuelve a ejecutar `build_exe.bat`: siempre empaqueta la version actual.
Todos los modulos del paquete `oic_monitor` se incluyen solos (`--collect-submodules oic_monitor`),
incluidos los que agregues.

`build/`, `dist/` y `*.spec` son archivos generados y estan en `.gitignore`.

### Usar el exe

1. Doble clic: se abre una ventana de consola y la app en el navegador (`http://localhost:8501`,
   solo accesible desde el mismo equipo). Cerrar la ventana detiene la app.
2. Si el navegador no tiene configuracion guardada, la app muestra la pantalla de **Configuracion**:
   se ingresan los datos o se importa un `oic_config.json`, se prueba la conexion y se guarda en el
   navegador.
3. Los resultados (inventarios, historial, descargas) se guardan por usuario en `%APPDATA%\OIC-Monitor`.
   Versiones anteriores guardaban ahi tambien `oic_config.json` y `ambientes.json`: ya no se usan y se
   pueden borrar.
4. Para cambiar la conexion: boton **Editar configuracion** en la barra lateral.

El primer arranque tarda unos segundos (descomprime el ejecutable).

### Si Windows bloquea el exe

El mensaje *"Una directiva de Control de aplicaciones bloqueo este archivo"* viene de **Smart App
Control** de Windows 11 (o del antivirus corporativo), que bloquea ejecutables sin firma digital y
sin reputacion. No es un error del build. Opciones:

- **Firmar el exe** con un certificado de firma de codigo (Authenticode) de la empresa, p.ej.
  `signtool sign /fd SHA256 /a /tr http://timestamp.digicert.com /td SHA256 dist\OIC-Monitor.exe`.
  Es la solucion recomendada para distribuirlo.
- Pedir a TI una excepcion o allowlist para la herramienta.
- Mientras tanto, se puede usar sin exe: `py -m streamlit run app.py`.

### Exe de consola (opcional)

Version sin interfaz del inventario (`py -m oic_monitor`, ~10 MB):

```bash
py -m PyInstaller --onefile --name oic-inventario --paths . oic_monitor/__main__.py
```

Queda en `dist\oic-inventario.exe`. Usa el `oic_config.json` junto al exe (o `--config ruta.json`);
opciones con `dist\oic-inventario.exe -h`.

## Desplegar en un servidor

La imagen no lleva credenciales ni datos: `.dockerignore` solo deja entrar `app.py`, `oic_monitor/` y
`requirements.txt`.

```bash
docker compose up -d --build
```

La app queda en el puerto `8501`. Sin Docker:

```bash
OIC_DATA_DIR=/srv/oic-monitor streamlit run app.py --server.address 0.0.0.0 --server.headless true
```

- **HTTPS obligatorio**: pon la app detras de un proxy con TLS (nginx, Traefik, un balanceador). Por
  HTTP la cookie viaja sin cifrar y el client secret queda expuesto en la red. El proxy debe dejar pasar
  WebSocket (`/_stcore/stream`, cabeceras `Upgrade` / `Connection`).
- Si el proxy publica la app bajo un prefijo (p.ej. `/oic`), define `STREAMLIT_SERVER_BASE_URL_PATH=oic`.
- `OIC_DATA_DIR` (en la imagen, `/data`, con un volumen) guarda inventarios, historial y `.car`
  descargados. Son datos del cliente, no credenciales, y los comparten todos los usuarios de una misma
  instancia OIC: el historial sirve para deshacer cambios hechos por cualquiera del equipo.
- El servidor necesita salida a internet hacia el Identity Domain y a la instancia OIC.
- La app no tiene login propio: cualquiera que llegue a la URL puede usarla con sus propias credenciales
  OIC. Para limitar quien entra, publicala solo en la red interna/VPN o detras de un proxy con SSO.

## Como obtiene los datos

| Dato | API |
|---|---|
| Proyectos | `GET /ic/api/integration/v1/projects` |
| Integraciones de un proyecto | `GET /projects/{id}/integrations` |
| Detalle de una integracion | `GET /projects/{id}/integrations/{code\|version}` |
| Payloads de ejemplo | `POST /projects/{id}/archive` (export, solo lectura) y lectura de los `.jca` |
| Despliegue de un proyecto | `GET /projects/{id}/deployments/{codigo}` |
| Actualizar versiones del despliegue | `POST /projects/{id}/deployments/{codigo}` (`X-HTTP-Method-Override: PATCH`) |
| Descarga del despliegue | `POST /projects/{id}/archive?enableAsync=true` con `label`, `GET /workRequests/{id}`, `GET /projects/{id}/archive?archiveName=` |
| Importar en destino | `POST /projects/archive` (multipart, `file`); reemplazo: `PUT /projects/archive` |
| Activar integracion | `POST /projects/{id}/integrations/{codigo%7Cversion}` (`X-HTTP-Method-Override: PATCH`, `{"status":"ACTIVATED"}`) |
| Revisar destino | `GET /projects/{id}`, `GET /projects/{id}/connections` |

Las integraciones que no pertenecen a un proyecto no tienen payloads: el export individual requiere
el feature `oic.console.export_intg_from_project`.

## Datos sensibles

Los archivos generados (`oic_snapshot_*.json`, CSV, JSON, HTML) contienen informacion del cliente y
estan excluidos por `.gitignore`.
