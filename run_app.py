"""
Lanzador de la app Streamlit para el ejecutable (PyInstaller). Ver build_exe.bat.
Abre la app en el navegador; cerrar esta ventana detiene la app.
"""
import os
import sys

from streamlit.web import cli as stcli

if __name__ == "__main__":
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    print("OIC Monitor: iniciando... se abrira en el navegador.")
    print("Para cerrar la aplicacion, cierra esta ventana.\n")
    sys.argv = [
        "streamlit", "run", os.path.join(base, "app_oic.py"),
        "--global.developmentMode=false",
        "--server.headless=false",          # abre el navegador
        "--server.address=localhost",       # solo accesible desde este equipo
        "--server.fileWatcherType=none",
        "--browser.gatherUsageStats=false",
        "--client.toolbarMode=viewer",      # oculta Deploy y menus de desarrollo
        "--theme.base=light",
    ]
    sys.exit(stcli.main())
