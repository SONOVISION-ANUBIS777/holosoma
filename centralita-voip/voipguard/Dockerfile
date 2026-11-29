FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends sox ca-certificates \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

RUN python - <<'PY'
import urllib.request, zipfile, pathlib
url = "https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip"
destino = pathlib.Path("/tmp/modelo.zip")
urllib.request.urlretrieve(url, destino)
with zipfile.ZipFile(destino) as z:
    z.extractall("/opt/vosk-model")
PY

RUN mv /opt/vosk-model/vosk-model-small-es-0.42 /opt/vosk-model/es

COPY risk_engine.py server.py /app/
COPY static /app/static

WORKDIR /app
ENV VOSK_MODEL=/opt/vosk-model/es

CMD ["python", "server.py"]
