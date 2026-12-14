# ⚖️ NyayMitra (न्याय मित्र)

**Voice-first Generative AI assistant that helps migrant and informal workers understand, verify and act on their labour rights - in six Indian languages.**

**🔗 Try it live: [nyaymitra-cox5.onrender.com](https://nyaymitra-cox5.onrender.com/)**  
<sub>Free server: if nobody has used it for 15 minutes, the first load takes about a minute while it wakes up.</sub>

Migrant workers often can't make sense of contracts, wage slips or official notices because of language barriers and legal jargon, which leaves them open to exploitation. NyayMitra lets a worker **speak** their problem or **show a document**, and replies with short, step-by-step guidance grounded only in verified government sources.

![NyayMitra answering a Hindi question about unpaid wages, with read-aloud and WhatsApp share buttons](docs/screenshot.png)
<sub>A Hindi question about unpaid wages: summary, urgency, steps, official sources, and read-aloud / WhatsApp buttons (sample response).</sub>

## ✨ What it does

| Pillar | How |
|---|---|
| **Understand** | Speech-to-text (Whisper) in Hindi, English, Bengali, Tamil, Telugu and Marathi (Hinglish works too); reads PDFs and photos of wage slips, letters and notices; explains in plain language. |
| **Verify** | Retrieval-Augmented Generation over a curated knowledge base. The model may only cite allow-listed official links; anything else is stripped. |
| **Connect** | Points the worker to the right channel: SAMADHAN, e-Shram (14434), SHe-Box, myScheme, NCS, emergency 112. |

Other features: 🔊 **read answers aloud** (phone's own voice, all 6 languages), 📲 **share on WhatsApp**, 💰 **minimum wage checker** (central government rates by work type, skill and city), urgency rating, document red-flag checks, a 32-topic verified knowledge base (including Indian workers abroad), saved case history, an honest "not found" fallback instead of made-up answers, an **admin dashboard**, and a reproducible **evaluation suite**.

<img src="docs/wage-check.png" alt="Minimum wage checker showing a ₹6,240 monthly shortfall" width="560">

<sub>Minimum wage checker: ₹600 a day for unskilled construction work in a big city is ₹6,240 a month below the legal minimum.</sub>

### 🌐 Languages

| Language | UI | Voice input | Answers |
|---|---|---|---|
| हिंदी Hindi | ✅ | ✅ | ✅ |
| English | ✅ | ✅ | ✅ |
| বাংলা Bengali | ✅ | ✅ | ✅ |
| தமிழ் Tamil | ✅ | ✅ | ✅ |
| తెలుగు Telugu | ✅ | ✅ | ✅ |
| मराठी Marathi | ✅ | ✅ | ✅ |

The knowledge base is written in English; multilingual Gemini embeddings retrieve it from questions in any of these languages, and Gemini answers in the user's language. UI translations live in `frontend/src/i18n.js` - corrections from native speakers are welcome.

### 📊 Admin dashboard

Open **http://localhost:5173/#/admin** (or the "Dashboard" link at the bottom of the app) to see total cases, median / p95 response time, the share of questions answered from sources, cases per day, and breakdowns by problem type, urgency and language, plus a filterable case table with delete. Without `ADMIN_TOKEN` the dashboard only opens from the same machine as the backend; **set `ADMIN_TOKEN` in `.env` before deploying** (also if the backend sits behind a reverse proxy on the same host).

**Privacy:** each browser keeps a random id in `localStorage` and sends it as `X-Client-Id`; the "Previous cases" list only shows that browser's own questions. Only the admin dashboard sees all cases.

**Fair use:** each visitor (by IP) can ask 6 questions a minute and 60 a day, and send 10 voice clips a minute, so one person or script can't use up the free API quota. Change these with `ASK_PER_MINUTE`, `ASK_PER_DAY`, `TRANSCRIBE_PER_MINUTE` and `TRANSCRIBE_PER_DAY` (0 turns a limit off).

![Admin dashboard](docs/dashboard.png)
<sub>Dashboard with sample data.</sub>

## 🏗️ Architecture

```mermaid
flowchart LR
    A[🎤 Voice / ✍️ Text<br/>📄 PDF / 📷 Photo] --> B[Groq Whisper<br/>speech → text]
    B --> C[Gemini embeddings<br/>cosine search<br/>top-5 trusted chunks]
    A --> D
    C --> D[Gemini Flash<br/>one grounded prompt<br/>JSON output]
    D --> E[Validator<br/>allow-listed links only]
    E --> F[Steps + sources<br/>+ helplines]
    E --> G[(SQLite<br/>case history)]
```

## 🧰 Tech stack

- **Frontend:** React 18 + Vite
- **Backend:** Python, FastAPI
- **Speech-to-text:** OpenAI Whisper (`whisper-large-v3-turbo`) via Groq API
- **Embeddings:** Gemini `gemini-embedding-001` (768-d, multilingual). Optional offline mode: `paraphrase-multilingual-MiniLM-L12-v2` with `EMBED_BACKEND=minilm`
- **Vector search:** cosine similarity over a small JSON index (~40 chunks - a vector database would be overkill), built automatically and rebuilt when knowledge files change
- **LLM:** Google Gemini Flash (multimodal - reads document photos directly)
- **Storage:** SQLite locally; Postgres (e.g. free [Neon](https://neon.tech)) when `DATABASE_URL` is set, so cases survive redeploys

## 📁 Project structure

```
NyayMitra/
├── backend/
│   ├── app/
│   │   ├── main.py        # FastAPI routes + pipeline
│   │   ├── stt.py         # Groq Whisper transcription
│   │   ├── rag.py         # embeddings + vector search
│   │   ├── ingest.py      # (optional) builds the index ahead of time
│   │   ├── llm.py         # Gemini call + output validation
│   │   ├── prompts.py     # grounded prompt templates
│   │   ├── documents.py   # PDF / image handling
│   │   ├── db.py          # SQLite case history
│   │   └── config.py
│   ├── knowledge/         # 32 verified knowledge files (Markdown)
│   ├── eval/              # evaluation suite (dataset, metrics, runner)
│   └── tests/
├── frontend/
│   └── src/               # React app (App.jsx, Admin.jsx, api.js, i18n.js)
└── .env.example
```

## 🚀 Getting started

**Prerequisites:** Python 3.11, Node.js 18+, free API keys from [Groq](https://console.groq.com/) and [Google AI Studio](https://aistudio.google.com/apikey).

### 1. Clone and add your keys

```bash
git clone https://github.com/deepankarkumar1310/NyayMitra.git
cd NyayMitra
cp .env.example .env      # Windows: copy .env.example .env
```

Open `.env` and paste your `GROQ_API_KEY` and `GEMINI_API_KEY`.

### 2. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend (new terminal)

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. The dev server proxies `/api` to the backend on port 8000.

The search index is built from `backend/knowledge/` on the first question (one Gemini embedding call) and saved in `backend/data/`. To run the search on your own machine instead, `pip install -r requirements-local.txt` and set `EMBED_BACKEND=minilm` in `.env` (downloads ~500 MB once).

> Microphone access needs `localhost` or HTTPS.

## ☁️ Deploy (one public link)

The `Dockerfile` builds the React app and serves it from the FastAPI backend, so the whole app runs at one URL. The image is ~300 MB and uses ~60 MB of memory, so it fits the free plan on [Render](https://render.com).

1. Sign up at render.com with your GitHub account.
2. **New → Blueprint**, pick this repository. Render reads `render.yaml`.
3. Fill in `GEMINI_API_KEY`, `GROQ_API_KEY` and `ADMIN_TOKEN` (a password for `/#/admin`), then **Apply**.
4. After the build (~5 min) the app is live at `https://nyaymitra-xxxx.onrender.com`. Every push to `main` redeploys it.

Free Render services sleep after 15 minutes without visitors (the next visit takes about a minute to wake up), and their disk is reset on every deploy or restart.

**Keep cases saved:** create a free Postgres database at [neon.tech](https://neon.tech), copy its connection string (`postgresql://...?sslmode=require`) and add it in Render as `DATABASE_URL`. The table is created automatically. Without it, cases are stored in SQLite and wiped on every redeploy (the dashboard shows a warning).

Run the same image locally with `docker build -t nyaymitra . && docker run -p 10000:10000 --env-file .env nyaymitra`.

## 🔌 API

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Status + whether keys are configured |
| POST | `/api/transcribe` | `audio` file (+ `language`) → `{ text }` |
| POST | `/api/ask` | `text`, `language` (`hi`/`en`/`bn`/`ta`/`te`/`mr`), optional `file` (PDF/JPG/PNG/WEBP) → guidance |
| GET | `/api/cases` | This browser's recent cases (`X-Client-Id` header) |
| GET | `/api/cases/{id}` | One of this browser's saved cases |
| GET | `/api/meta` | Supported languages and helplines |
| GET | `/api/admin/stats` | Dashboard statistics (`X-Admin-Token` if `ADMIN_TOKEN` is set, otherwise localhost only) |
| GET | `/api/admin/cases` | All cases for the dashboard |
| DELETE | `/api/admin/cases/{id}` | Delete a case |

Interactive docs: http://localhost:8000/docs

Example:

```bash
curl -F "text=I have not been paid for three months" -F "language=en" http://localhost:8000/api/ask
```

## 🧪 Tests

Gemini, Groq and the embeddings are mocked, so tests need no API keys or model downloads (set `TEST_DATABASE_URL` to also run the Postgres tests; CI does):

```bash
cd backend
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

GitHub Actions runs the backend tests and the frontend build on every push.

## 📏 Evaluation

`backend/eval/` measures the metrics from the project proposal on a labelled set of **46 questions** (32 topics, 6 languages, plus an off-topic question that should return "not found"):

| Area | Metrics |
|---|---|
| Retrieval | Hit@1, Hit@5, MRR - is the right knowledge file in the top 5? (per language too) |
| Guidance | crisis-type accuracy, answers citing a valid official source, expected source cited, off-topic correctly marked "not found", response time p50 / p95 |
| Speech-to-text | WER and CER (character error rate - better for Indic scripts), transcription time |

```bash
cd backend
python -m eval.run --retrieval-only      # search only (needs GEMINI_API_KEY, or EMBED_BACKEND=minilm)
python -m eval.run                       # + Gemini (needs GEMINI_API_KEY, ~3-4 min with rate-limit delay)
```

For WER/CER, record a few short voice clips, put them in `backend/eval/audio/`, copy `manifest.example.json` to `manifest.json` with the exact spoken text, and run `python -m eval.run --asr`.

Reports are saved to `backend/eval/results/` as Markdown and JSON - paste the tables into your project report.

## 🧠 Prompt engineering

- **Role + task:** explain the worker's problem in simple Hindi/English
- **Context:** transcript + document text/photo + top-5 retrieved chunks
- **Grounding:** answer only from the retrieved sources
- **Fallback:** if nothing relevant is found, say so and give the helpline / SAMADHAN
- **Format:** strict JSON (summary, urgency, steps, document findings, sources)
- **Allow-list:** official links only - unknown URLs are removed after generation

## 📚 Extending the knowledge base

Add a Markdown file to `backend/knowledge/` with front matter:

```markdown
---
title: Topic name
source: Source name
url: https://official-site.gov.in/
---
Content...
```

Add the URL to `TRUSTED_SOURCES` in `backend/app/config.py`, and restart the backend - the index rebuilds itself when knowledge files change.

## 🗺️ Roadmap

- [ ] Read-aloud answers (text-to-speech) for low-literacy users
- [x] Bengali, Tamil, Telugu, Marathi
- [ ] Odia, Gujarati, Kannada, Bhojpuri
- [ ] WhatsApp bot
- [ ] State-wise minimum wage lookup
- [x] Admin dashboard
- [x] Evaluation suite (retrieval, guidance, WER/CER)
- [x] Docker + cloud deployment (Render, optional Postgres on Neon)

## ⚠️ Disclaimer

NyayMitra is an academic project and **not legal advice**. Laws and schemes change; always confirm on official government portals or with the Labour Department.

## 👤 Author

Designed and built by **Deepankar Kumar** ([@deepankarkumar1310](https://github.com/deepankarkumar1310)) as a
course project for **21CSE306P - Applied Generative AI** (B.Tech, 5th Sem, 2026-27), School of Computing.

Faculty in-charge: Dr. Vaishnavi Moorthy & Dr. R. Swathy, Department of Networking and Communications.

## 📄 License

[MIT](LICENSE)
