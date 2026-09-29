@echo off
REM Genera dist\OIC-Monitor.exe (app Streamlit completa en un solo archivo).
REM La configuracion NO va dentro del exe: se carga desde la app o desde oic_config.json junto al exe.
cd /d "%~dp0"
py -m pip install -q -r requirements.txt pyinstaller || exit /b 1
py -m PyInstaller --noconfirm --clean --onefile --name OIC-Monitor ^
  --collect-all streamlit ^
  --copy-metadata streamlit ^
  --hidden-import oic_integraciones ^
  --add-data "app_oic.py;." ^
  --add-data "oic_integraciones.py;." ^
  run_app.py || exit /b 1
echo.
echo Listo: dist\OIC-Monitor.exe
