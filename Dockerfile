# App web (Streamlit). La imagen no lleva credenciales: cada usuario guarda la conexion OIC en su navegador (cookie).
# En /data quedan los datos de la app (inventarios, historial, .car descargados): montar un volumen.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OIC_DATA_DIR=/data \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_FILE_WATCHER_TYPE=none \
    STREAMLIT_GLOBAL_DEVELOPMENT_MODE=false \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_CLIENT_TOOLBAR_MODE=viewer \
    STREAMLIT_THEME_BASE=light

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# solo el codigo (ver .dockerignore): nada de oic_config.json, snapshots ni descargas
COPY app.py .
COPY oic_monitor/ oic_monitor/

RUN useradd --create-home --uid 10001 oic && mkdir -p /data && chown oic /data
USER oic
VOLUME /data
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=4)"

CMD ["streamlit", "run", "app.py"]
