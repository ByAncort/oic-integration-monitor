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
con PyInstaller usando `run_app.py` como punto de entrada, que levanta Streamlit con `app_oic.py`.

**Si cambias el codigo** (`app_oic.py`, `oic_integraciones.py`) solo vuelve a ejecutar
`build_exe.bat`: siempre empaqueta la version actual.

**Si agregas un modulo `.py` nuevo** que importe la app, agregalo en `build_exe.bat`:

```bat
  --hidden-import nombre_modulo ^
  --add-data "nombre_modulo.py;." ^
```

`build/`, `dist/` y `*.spec` son archivos generados y estan en `.gitignore`.

### Usar el exe

1. Doble clic: se abre una ventana de consola y la app en el navegador (`http://localhost:8501`,
   solo accesible desde el mismo equipo). Cerrar la ventana detiene la app.
2. Si no hay configuracion, la app muestra la pantalla de **Configuracion**: se ingresan los datos
   o se importa un `oic_config.json`, se prueba la conexion y se guarda.
3. La configuracion y los resultados se guardan por usuario en `%APPDATA%\OIC-Monitor`.
   Si hay un `oic_config.json` junto al `.exe`, se usa ese.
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
- Mientras tanto, se puede usar sin exe: `py -m streamlit run app_oic.py`.

### Exe de consola (opcional)

Version sin interfaz del inventario (`oic_integraciones.py`, ~10 MB):

```bash
py -m PyInstaller --onefile --name oic-inventario oic_integraciones.py
```

Queda en `dist\oic-inventario.exe`. Usa el `oic_config.json` junto al exe (o `--config ruta.json`);
opciones con `dist\oic-inventario.exe -h`.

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
