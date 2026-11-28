# Paper Desk en Docker (servidor, NAS, Raspberry Pi de 64 bits…).
#   cp .env.example qqqbots_data/.env   (o déjalo vacío y pon las claves desde el panel)
#   docker compose up -d                 y abre http://127.0.0.1:8050
# Dentro del contenedor el panel recibe las visitas "desde fuera", así que pide el código de acceso: sale en
# `docker compose logs` la primera vez y se guarda en qqqbots_data/.env (PANEL_TOKEN).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=America/New_York \
    QQQBOTS_ENV_FILE=/app/qqqbots_data/.env \
    REMOTE_ACCESS=1

WORKDIR /app
COPY qqqbots/requirements.txt qqqbots/requirements.txt
RUN pip install -r qqqbots/requirements.txt
COPY qqqbots qqqbots
COPY comunidad comunidad

RUN useradd --create-home --uid 1000 paperdesk \
    && mkdir -p qqqbots_data privado \
    && chown -R paperdesk:paperdesk /app
USER paperdesk

EXPOSE 8050
VOLUME ["/app/qqqbots_data", "/app/privado"]
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8050/api/v2/version', timeout=4); sys.exit(0)"
CMD ["python", "-m", "qqqbots", "supervise"]
