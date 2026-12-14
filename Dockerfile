# One container: builds the React app and serves it from the FastAPI backend,
# so the whole app runs at one URL. Used by Render (render.yaml); works on any
# Docker host. Needs GEMINI_API_KEY and GROQ_API_KEY at runtime.

FROM node:20-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    NYAYMITRA_DATA_DIR=/app/backend/data
WORKDIR /app/backend

COPY backend/requirements.txt ./
RUN pip install -r requirements.txt

COPY backend/ ./
COPY --from=web /web/dist /app/frontend/dist

# Run as a normal user that can write the SQLite case DB and search index.
RUN useradd -m -u 1000 user && mkdir -p data && chown -R user /app
USER user

EXPOSE 10000
# The search index is built from backend/knowledge on the first question.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
