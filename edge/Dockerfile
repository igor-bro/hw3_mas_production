FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SMART_HOME_DATA=/data \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt edge/requirements-edge.txt ./
RUN pip install -r requirements.txt -r requirements-edge.txt

COPY . .

RUN mkdir -p /data && useradd -m -u 1000 smarthome && chown -R smarthome:smarthome /app /data
USER smarthome

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health')"

CMD ["python", "-m", "uvicorn", "edge.gateway:app", "--host", "0.0.0.0", "--port", "8080"]
