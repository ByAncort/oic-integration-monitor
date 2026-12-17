"""App Streamlit. Punto de entrada: app.py en la raiz del proyecto (py -m streamlit run app.py).

  app            arma la pagina: configuracion, barra lateral y pestanas
  setup          pantalla de configuracion de la conexion
  browser_store  conexion y ambientes destino guardados en el navegador (cookies)
  sidebar        barra lateral (conexion y carga del inventario)
  loader         carga del inventario desde OIC (con barra de progreso)
  inventory      pestana Inventario y detalle de una integracion
  compare        pestana Comparar ambientes (versiones activas)
  environments   alta / edicion de ambientes
  deployments    pestana Despliegues: busqueda y descarga
  migration      vista Pasar a otro ambiente
  history        vista Historial de despliegues (deshacer)
"""
