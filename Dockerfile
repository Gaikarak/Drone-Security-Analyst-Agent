# Stage 1: build the dashboard
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# Stage 2: Python 3.11 runtime. No model key is baked in; OPENROUTER_API_KEY is only read at run time.
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 FASTEMBED_CACHE_PATH=/models PORT=8000 EMBEDDER=fast

COPY requirements.txt requirements-fast.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# Prefetch the small ONNX embedder; if it cannot be fetched the app silently uses HashEmbedder.
RUN pip install --no-cache-dir -r requirements-fast.txt \
 && python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')" \
 || echo "fastembed prefetch skipped; falling back to HashEmbedder"

COPY src ./src
COPY config ./config
COPY scenarios ./scenarios
COPY scripts ./scripts
COPY data ./data
COPY --from=web /web/dist ./web/dist

# Precompute the demo run (SQLite + Qdrant folder) so first paint reads stored data only.
RUN python scripts/seed_demo.py

EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/health')"
CMD ["python", "scripts/run_server.py"]