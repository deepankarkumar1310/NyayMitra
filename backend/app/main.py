"""NyayMitra API.

Pipeline for /api/ask:
    text (typed or transcribed) + optional PDF/photo
      -> retrieve top-5 trusted chunks (Gemini embeddings, cosine search)
      -> one grounded Gemini call
      -> validate output (allow-listed links only)
      -> save case in SQLite
"""

import hmac
import logging
import re
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import config, db
from .documents import DocumentError, load_document
from .llm import GuidanceError, generate_guidance
from .rag import retrieve
from .ratelimit import limit_ask, limit_transcribe
from .stt import TranscriptionError, transcribe_audio

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("nyaymitra")


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.ensure_dirs()
    db.init_db()
    yield


app = FastAPI(title="NyayMitra API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


def _language(value: str) -> str:
    return value if value in config.LANGUAGES else config.DEFAULT_LANGUAGE


# Requests from these hosts may use the admin API when no ADMIN_TOKEN is set.
LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}

# A random id the browser generates once and keeps in localStorage. Each browser
# only sees its own case history; it is not a login, just a private handle.
CLIENT_ID = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def require_admin(request: Request, x_admin_token: str = Header("")) -> None:
    """Admin routes need the X-Admin-Token header when ADMIN_TOKEN is set.

    Without a token the dashboard is only served to requests from this machine,
    so a deployed instance never exposes every worker's case history by default.
    """
    if config.ADMIN_TOKEN:
        if not hmac.compare_digest(x_admin_token.encode(), config.ADMIN_TOKEN.encode()):
            raise HTTPException(401, "Admin token required.")
        return
    host = request.client.host if request.client else ""
    if host not in LOCAL_HOSTS:
        raise HTTPException(401, "Admin token required. Set ADMIN_TOKEN on the server.")


def client_id(x_client_id: str = Header("")) -> str | None:
    return x_client_id if CLIENT_ID.match(x_client_id) else None


async def _read_limited(upload: UploadFile) -> bytes:
    """Read an upload, refusing it as soon as it passes MAX_UPLOAD_BYTES."""
    data = await upload.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "The file is too large (max 15 MB).")
    return data


@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "app": "nyaymitra",
        "groq_key": bool(config.GROQ_API_KEY),
        "gemini_key": bool(config.GEMINI_API_KEY),
    }


@app.get("/api/meta")
def meta() -> dict:
    return {
        "languages": [{"code": c, "name": n[1]} for c, n in config.LANGUAGES.items()],
        "helplines": [{"name": k, "number": v} for k, v in config.HELPLINES.items()],
        "admin_protected": bool(config.ADMIN_TOKEN),
    }


@app.post("/api/transcribe", dependencies=[Depends(limit_transcribe)])
async def transcribe(audio: UploadFile = File(...), language: str = Form("hi")) -> dict:
    content_type = (audio.content_type or "").split(";")[0].lower()
    if content_type and content_type not in config.AUDIO_TYPES:
        raise HTTPException(415, "Unsupported audio format.")
    data = await _read_limited(audio)
    try:
        text = await run_in_threadpool(
            transcribe_audio, data, audio.filename or "audio.webm", content_type, _language(language)
        )
    except TranscriptionError as exc:
        raise HTTPException(exc.status, str(exc))
    return {"text": text}


@app.post("/api/ask", dependencies=[Depends(limit_ask)])
async def ask(
    text: str = Form(""),
    language: str = Form("hi"),
    file: UploadFile | None = File(None),
    owner: str | None = Depends(client_id),
) -> dict:
    started = time.perf_counter()
    language = _language(language)
    question = text.strip()[: config.MAX_QUESTION_CHARS]

    document = None
    if file is not None and file.filename:
        try:
            document = load_document(file.filename, file.content_type or "", await _read_limited(file))
        except DocumentError as exc:
            raise HTTPException(400, str(exc))

    if not question and document is None:
        raise HTTPException(400, "Please type or speak your problem, or attach a document.")

    query = " ".join(filter(None, [question, document.text[:1000] if document else ""]))
    t_search = time.perf_counter()
    try:
        chunks = await run_in_threadpool(retrieve, query or "worker documents wages rights")
    except Exception:  # missing index / model download failure should not crash the API
        log.exception("Retrieval failed; continuing without sources")
        chunks = []

    t_llm = time.perf_counter()
    try:
        answer = await run_in_threadpool(generate_guidance, question, language, chunks, document)
    except GuidanceError as exc:
        if exc.busy:
            # Shown to the user in their language by the frontend ("busy" key).
            raise HTTPException(503, "busy")
        raise HTTPException(502, str(exc))

    latency_ms = round((time.perf_counter() - started) * 1000)
    log.info(
        "ask: total %d ms (search %d ms, gemini %d ms), lang=%s, doc=%s",
        latency_ms,
        (t_llm - t_search) * 1000,
        (time.perf_counter() - t_llm) * 1000,
        language,
        bool(document),
    )
    case_id = db.save_case(
        language, question, document.name if document else None, answer, latency_ms, client_id=owner
    )
    return {"id": case_id, "language": language, "question": question, "latency_ms": latency_ms, **answer}


@app.get("/api/cases")
def cases(limit: int = 20, owner: str | None = Depends(client_id)) -> list[dict]:
    """This browser's own cases only (none without a valid X-Client-Id)."""
    if owner is None:
        return []
    return db.list_cases(max(1, min(limit, 100)), client_id=owner)


@app.get("/api/cases/{case_id}")
def case_detail(case_id: int, owner: str | None = Depends(client_id)) -> dict:
    case = db.get_case(case_id, client_id=owner) if owner else None
    if case is None:
        raise HTTPException(404, "Case not found.")
    return case


# --- Admin ---------------------------------------------------------------


@app.get("/api/admin/stats", dependencies=[Depends(require_admin)])
def admin_stats(days: int = 14) -> dict:
    # "sqlite" means cases live on the server's own disk, which free hosts wipe on redeploy.
    return {**db.stats(max(1, min(days, 90))), "storage": "postgres" if db.using_postgres() else "sqlite"}


@app.get("/api/admin/cases", dependencies=[Depends(require_admin)])
def admin_cases(limit: int = 100) -> list[dict]:
    return db.list_cases(max(1, min(limit, 500)))


@app.delete("/api/admin/cases/{case_id}", dependencies=[Depends(require_admin)])
def admin_delete_case(case_id: int) -> dict:
    if not db.delete_case(case_id):
        raise HTTPException(404, "Case not found.")
    return {"deleted": case_id}


# --- Website -------------------------------------------------------------
# When the React app has been built (frontend/dist, e.g. in the Docker image),
# serve it from the same server so the whole app lives at one URL.
# Registered last so every /api route above takes priority.
if config.FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="web")

