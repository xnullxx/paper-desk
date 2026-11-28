# Construir desde la raíz del proyecto:  docker build -f qqqbots/Dockerfile -t qqqbots .
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 TZ=America/New_York
WORKDIR /app
COPY qqqbots/requirements.txt qqqbots/requirements.txt
RUN pip install --no-cache-dir -r qqqbots/requirements.txt
COPY qqqbots qqqbots
VOLUME /app/qqqbots_data
EXPOSE 8050
CMD ["python", "-m", "qqqbots", "run"]
