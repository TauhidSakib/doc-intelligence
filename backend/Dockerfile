FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-eng libglib2.0-0 libgl1 libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
ARG DEV=1
RUN pip install -r $( [ "$DEV" = "1" ] && echo requirements-dev.txt || echo requirements.txt )

# bake the embedding model into the image (no download at runtime)
ENV EMBED_CACHE_DIR=/opt/models HF_HUB_DISABLE_TELEMETRY=1
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('nomic-ai/nomic-embed-text-v1.5-Q', cache_dir='/opt/models')" \
    && chmod -R a+rX /opt/models

COPY . .
# run as an unprivileged user; uploads live on a volume
RUN useradd -m -u 10001 app && mkdir -p /data/uploads && chown -R app:app /data /app
USER app

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --retries=5 CMD curl -fsS http://localhost:8000/health || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
