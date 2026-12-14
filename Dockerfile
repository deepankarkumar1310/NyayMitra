# One container: builds the React app and serves it from the FastAPI backend.
# Used for the Hugging Face Space (port 7860); works on any Docker host.

FROM node:20-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface \
    NYAYMITRA_DATA_DIR=/app/backend/data
WORKDIR /app/backend

# CPU-only PyTorch keeps the image ~2 GB smaller than the default CUDA build.
COPY backend/requirements.txt ./
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r requirements.txt

COPY backend/ ./
COPY --from=web /web/dist /app/frontend/dist

# Download the embedding model and build the knowledge index at build time,
# so the first question is fast. No API keys are needed for this step.
RUN python -m app.ingest

# Hugging Face runs containers as user 1000; let it write the SQLite case DB.
RUN useradd -m -u 1000 user && chown -R user /app
USER user

EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
