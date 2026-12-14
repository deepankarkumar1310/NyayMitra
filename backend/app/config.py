"""Central configuration for the NyayMitra backend.

All secrets come from environment variables (loaded from a `.env` file in the
project root or in `backend/`). Nothing secret is ever hard-coded here.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

load_dotenv(PROJECT_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


# --- API keys -------------------------------------------------------------
GROQ_API_KEY = _env("GROQ_API_KEY")
GEMINI_API_KEY = _env("GEMINI_API_KEY")

# --- Models ---------------------------------------------------------------
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-flash-latest")
# Tried in order when the main model is overloaded (comma-separated).
GEMINI_FALLBACK_MODELS = [
    m.strip() for m in _env("GEMINI_FALLBACK_MODELS", "gemini-flash-lite-latest").split(",") if m.strip()
]
# Thinking tokens make answers slower (15-40 s). 0 = off; empty = model default.
GEMINI_THINKING_BUDGET = _env("GEMINI_THINKING_BUDGET", "0")
GEMINI_TIMEOUT_S = int(_env("GEMINI_TIMEOUT_S", "40"))
WHISPER_MODEL = _env("WHISPER_MODEL", "whisper-large-v3-turbo")
# Search embeddings: "gemini" (default, API, no model download) or "minilm" (local).
EMBED_BACKEND = _env("EMBED_BACKEND", "gemini").lower()
if EMBED_BACKEND not in {"gemini", "minilm"}:
    EMBED_BACKEND = "gemini"
GEMINI_EMBED_MODEL = _env("GEMINI_EMBED_MODEL", "gemini-embedding-001")
GEMINI_EMBED_DIM = int(_env("GEMINI_EMBED_DIM", "768"))
MINILM_MODEL = _env(
    "MINILM_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)
GROQ_TRANSCRIBE_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

# --- Storage --------------------------------------------------------------
DATA_DIR = Path(_env("NYAYMITRA_DATA_DIR") or BACKEND_DIR / "data")
KNOWLEDGE_DIR = BACKEND_DIR / "knowledge"
DB_PATH = DATA_DIR / "cases.db"
# Optional Postgres for case history (e.g. a free Neon database). When set,
# cases survive restarts/redeploys; otherwise SQLite at DB_PATH is used.
DATABASE_URL = _env("DATABASE_URL")

# Built React app (npm run build). Served by the API when present.
FRONTEND_DIST = Path(_env("NYAYMITRA_FRONTEND_DIST") or PROJECT_DIR / "frontend" / "dist")

# --- Limits ---------------------------------------------------------------
TOP_K = 5
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_DOC_CHARS = 12_000
MAX_QUESTION_CHARS = 4_000

AUDIO_TYPES = {
    "audio/webm", "audio/ogg", "audio/wav", "audio/x-wav", "audio/mpeg",
    "audio/mp3", "audio/mp4", "audio/m4a", "audio/x-m4a",
}
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
PDF_TYPE = "application/pdf"

# code -> (English name used in prompts, native name shown in the UI).
# All codes are supported by Whisper for speech-to-text.
LANGUAGES = {
    "hi": ("Hindi (Devanagari script)", "हिंदी"),
    "en": ("English", "English"),
    "bn": ("Bengali (Bengali script)", "বাংলা"),
    "ta": ("Tamil (Tamil script)", "தமிழ்"),
    "te": ("Telugu (Telugu script)", "తెలుగు"),
    "mr": ("Marathi (Devanagari script)", "मराठी"),
}
DEFAULT_LANGUAGE = "hi"
CRISIS_TYPES = {
    "unpaid_wages", "termination", "injury", "harassment",
    "documents", "schemes", "jobs", "social_security", "safety",
    "bonded_labour", "child_labour", "fraud", "other",
}
URGENCY_LEVELS = {"low", "medium", "high", "critical"}

# Official links the model is allowed to cite. Anything else is dropped.
TRUSTED_SOURCES = {
    "SAMADHAN (Ministry of Labour & Employment)": "https://samadhan.labour.gov.in/",
    "e-Shram": "https://eshram.gov.in/",
    "myScheme": "https://www.myscheme.gov.in/",
    "National Career Service": "https://www.ncs.gov.in/",
    "SHe-Box": "https://shebox.wcd.gov.in/",
    "Ministry of Labour & Employment": "https://labour.gov.in/",
    "EPFO": "https://www.epfindia.gov.in/",
    "ESIC": "https://esic.gov.in/",
    "PENCIL portal": "https://pencil.gov.in/",
    "Ayushman Bharat PM-JAY": "https://pmjay.gov.in/",
    "National Food Security Portal": "https://nfsa.gov.in/",
    "NALSA (National Legal Services Authority)": "https://nalsa.gov.in/",
    "National Cyber Crime Reporting Portal": "https://cybercrime.gov.in/",
    "MADAD (Ministry of External Affairs)": "https://www.madad.gov.in/",
    "eMigrate (Ministry of External Affairs)": "https://emigrate.gov.in/",
    "Ministry of External Affairs": "https://www.mea.gov.in/",
}

HELPLINES = {
    "e-Shram helpline": "14434",
    "Emergency (police / ambulance)": "112",
    "Women helpline": "181",
    "Free legal aid (NALSA)": "15100",
    "Cyber fraud": "1930",
    "Child helpline": "1098",
    "Ayushman Bharat PM-JAY": "14555",
}

# Optional: if set, /api/admin/* requires the header `X-Admin-Token: <value>`.
ADMIN_TOKEN = _env("ADMIN_TOKEN")

# Rate limits per visitor IP (0 turns a limit off). Keeps the free API quota
# from being used up by one person or a script.
def _int_env(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


ASK_PER_MINUTE = _int_env("ASK_PER_MINUTE", 6)
ASK_PER_DAY = _int_env("ASK_PER_DAY", 60)
TRANSCRIBE_PER_MINUTE = _int_env("TRANSCRIBE_PER_MINUTE", 10)
TRANSCRIBE_PER_DAY = _int_env("TRANSCRIBE_PER_DAY", 150)
# Read the visitor IP from proxy headers (right on Render; turn off if the app
# is exposed directly to the internet with no proxy in front).
TRUST_PROXY_HEADERS = _env("TRUST_PROXY_HEADERS", "1").lower() not in {"0", "false", "no"}

CORS_ORIGINS = [
    o.strip()
    for o in _env("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if o.strip()
]


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
