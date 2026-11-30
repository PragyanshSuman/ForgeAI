# ForgeAI backend image. Build context is the REPOSITORY ROOT (so committed demo runs are included):
#   docker build -f backend/Dockerfile -t forgeai-backend .
#   docker run -p 8000:8000 --env-file backend/.env forgeai-backend
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf-cache \
    PORT=8000

WORKDIR /app

# CPU-only torch first (much smaller than the default CUDA wheel), then the rest.
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --upgrade pip \
 && pip install torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r backend/requirements.txt

# Bake the embedding model into the image so cold starts don't download it.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

COPY backend/ backend/
COPY demos/ demos/

RUN useradd --create-home --uid 10001 forge \
 && mkdir -p /var/data && chown -R forge:forge /app /var/data /opt/hf-cache
USER forge
WORKDIR /app/backend

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health')"

# One worker: factory runs execute in an in-process thread pool tracked in the DB.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
