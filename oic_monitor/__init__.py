"""OIC Monitor: inventario de integraciones y descarga de despliegues de Oracle Integration 3.

Modulos:
  config      rutas de la app y configuracion de la conexion (oic_config.json)
  errors      OicError y formato de errores HTTP
  auth        token OAuth2 client_credentials
  client      cliente de la API REST de OIC (proyectos, integraciones, despliegues, exports)
  inventory   normalizacion de integraciones a filas del inventario
  payloads    extraccion de payloads de ejemplo desde un export (.car)
  deployments resolucion de versiones de un despliegue
  storage     archivos locales: snapshots e historial de despliegues
  report      vista HTML autocontenida del inventario
  cli         inventario por consola (py -m oic_monitor)
  ui          app Streamlit
"""
