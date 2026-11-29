FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends sox espeak-ng ca-certificates \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

RUN python - <<'PY'
import pathlib, urllib.request
base = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/es/es_MX/ald/medium"
carpeta = pathlib.Path("/opt/piper")
carpeta.mkdir(parents=True, exist_ok=True)
for nombre in ("es_MX-ald-medium.onnx", "es_MX-ald-medium.onnx.json"):
    urllib.request.urlretrieve("{}/{}?download=true".format(base, nombre), carpeta / nombre)
PY

COPY cerebro.py voz.py ami.py server.py /app/
COPY static /app/static

WORKDIR /app
ENV PIPER_MODEL=/opt/piper/es_MX-ald-medium.onnx

CMD ["python", "server.py"]
