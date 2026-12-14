"""API and pipeline tests.

Gemini, Groq and the embedding search are mocked, so these run offline without API keys
or model downloads:
    python -m unittest discover -s tests -v
"""

import os

# Never let tests touch a real database configured in .env.
os.environ["DATABASE_URL"] = ""
# Rate limits off for the general tests; RateLimitTests switch them on.
for _name in ("ASK_PER_MINUTE", "ASK_PER_DAY", "TRANSCRIBE_PER_MINUTE", "TRANSCRIBE_PER_DAY"):
    os.environ[_name] = "0"


import hashlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app import config, main, rag
from app.llm import fallback_answer, parse_json, sanitize_answer
from app.rag import chunk_text, parse_knowledge_file
from app.stt import TranscriptionError

CHUNKS = [
    {
        "text": "File a complaint on SAMADHAN for unpaid wages.",
        "title": "Unpaid wages",
        "source": "SAMADHAN",
        "url": "https://samadhan.labour.gov.in/",
        "score": 0.8,
    }
]

GOOD_ANSWER = {
    "summary": "You have not been paid for three months.",
    "crisis_type": "unpaid_wages",
    "urgency": "high",
    "steps": ["Collect wage proof", "File on SAMADHAN"],
    "document_findings": [],
    "sources": [{"name": "SAMADHAN", "url": "https://samadhan.labour.gov.in/"}],
    "not_found": False,
}


def blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class SanitizeTests(unittest.TestCase):
    def test_drops_untrusted_urls_and_clamps_enums(self):
        raw = {
            **GOOD_ANSWER,
            "crisis_type": "made_up",
            "urgency": "extreme",
            "sources": [
                {"name": "Fake", "url": "https://fake-portal.example/"},
                {"name": "e-Shram", "url": "https://eshram.gov.in"},
                {"name": "dup", "url": "https://eshram.gov.in/"},
            ],
        }
        out = sanitize_answer(raw, "en", CHUNKS)
        self.assertEqual(out["crisis_type"], "other")
        self.assertEqual(out["urgency"], "medium")
        self.assertEqual([s["name"] for s in out["sources"]], ["e-Shram"])

    def test_empty_steps_returns_fallback(self):
        out = sanitize_answer({"summary": "x", "steps": []}, "hi", [])
        self.assertTrue(out["not_found"])
        self.assertIn("14434", out["steps"][0])

    def test_parse_json_handles_fences(self):
        self.assertEqual(parse_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(parse_json('Here: {"a": 2} done'), {"a": 2})
        with self.assertRaises(ValueError):
            parse_json("[1, 2]")

    def test_fallback_has_trusted_sources(self):
        urls = {s["url"] for s in fallback_answer("en")["sources"]}
        self.assertTrue(urls <= set(config.TRUSTED_SOURCES.values()))


class KnowledgeTests(unittest.TestCase):
    def test_every_knowledge_file_has_trusted_url(self):
        files = list(config.KNOWLEDGE_DIR.glob("*.md"))
        self.assertGreater(len(files), 0)
        trusted = set(config.TRUSTED_SOURCES.values())
        for path in files:
            meta, body = parse_knowledge_file(path)
            self.assertIn(meta["url"], trusted, path.name)
            self.assertTrue(chunk_text(body), path.name)

    def test_chunking_respects_size(self):
        text = "\n\n".join(["word " * 50] * 10)
        self.assertTrue(all(len(c) <= 900 for c in chunk_text(text)))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(config, "DB_PATH", Path(self.tmp.name) / "test.db"),
            patch.object(config, "DATA_DIR", Path(self.tmp.name)),
            patch("app.main.retrieve", return_value=CHUNKS),
        ]
        for p in self.patches:
            p.start()
        self.guidance = patch("app.main.generate_guidance", return_value=GOOD_ANSWER).start()
        self.patches.append(self.guidance)
        # Every request comes from one browser with its own case history.
        self.client = TestClient(main.app, headers={"X-Client-Id": "browser-aaaaaaaaaaaaaaaa"})
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        patch.stopall()
        self.tmp.cleanup()

    def test_health(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["app"], "nyaymitra")

    def test_ask_text_saves_case(self):
        r = self.client.post("/api/ask", data={"text": "3 months no salary", "language": "en"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["crisis_type"], "unpaid_wages")

        cases = self.client.get("/api/cases").json()
        self.assertEqual(len(cases), 1)
        detail = self.client.get(f"/api/cases/{body['id']}").json()
        self.assertEqual(detail["answer"]["steps"], GOOD_ANSWER["steps"])

    def test_ask_requires_input(self):
        r = self.client.post("/api/ask", data={"text": "  ", "language": "hi"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get("/api/cases").json(), [])

    def test_ask_with_pdf_only(self):
        r = self.client.post(
            "/api/ask",
            data={"language": "hi"},
            files={"file": ("slip.pdf", blank_pdf(), "application/pdf")},
        )
        self.assertEqual(r.status_code, 200, r.text)
        document = self.guidance.call_args.args[3]
        self.assertEqual(document.mime_type, "application/pdf")

    def test_ask_with_image_passes_bytes(self):
        r = self.client.post(
            "/api/ask",
            data={"text": "check this", "language": "en"},
            files={"file": ("slip.png", b"\x89PNG fake", "image/png")},
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(self.guidance.call_args.args[3].is_image)

    def test_rejects_unsupported_file(self):
        r = self.client.post(
            "/api/ask",
            data={"text": "hi"},
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        self.assertEqual(r.status_code, 400)

    def test_retrieval_failure_still_answers(self):
        with patch("app.main.retrieve", side_effect=RuntimeError("no index")):
            r = self.client.post("/api/ask", data={"text": "injury", "language": "en"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.guidance.call_args.args[2], [])

    def test_unknown_case_404(self):
        self.assertEqual(self.client.get("/api/cases/999").status_code, 404)

    def test_transcribe(self):
        with patch("app.main.transcribe_audio", return_value="वेतन नहीं मिला"):
            r = self.client.post(
                "/api/transcribe",
                files={"audio": ("a.webm", b"audio", "audio/webm")},
                data={"language": "hi"},
            )
        self.assertEqual(r.json(), {"text": "वेतन नहीं मिला"})

    def test_transcribe_missing_key(self):
        with patch.object(config, "GROQ_API_KEY", ""):
            r = self.client.post(
                "/api/transcribe", files={"audio": ("a.webm", b"audio", "audio/webm")}
            )
        self.assertEqual(r.status_code, 503)
        self.assertIn("GROQ_API_KEY", r.json()["detail"])

    def test_transcribe_rejects_non_audio(self):
        r = self.client.post("/api/transcribe", files={"audio": ("a.txt", b"x", "text/plain")})
        self.assertEqual(r.status_code, 415)


if __name__ == "__main__":
    unittest.main()


class PrivacyAndUploadTests(unittest.TestCase):
    """Case history is private to the browser that asked; uploads are size-limited."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patch.object(config, "DB_PATH", Path(self.tmp.name) / "p.db").start()
        patch.object(config, "DATA_DIR", Path(self.tmp.name)).start()
        patch("app.main.retrieve", return_value=CHUNKS).start()
        patch("app.main.generate_guidance", return_value=GOOD_ANSWER).start()
        self.client = TestClient(main.app)
        self.client.__enter__()
        self.alice = {"X-Client-Id": "alice-1111111111111111"}
        self.bob = {"X-Client-Id": "bob-22222222222222222222"}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        patch.stopall()
        self.tmp.cleanup()

    def test_cases_are_only_visible_to_their_browser(self):
        case_id = self.client.post("/api/ask", data={"text": "no salary"}, headers=self.alice).json()["id"]
        self.assertEqual(len(self.client.get("/api/cases", headers=self.alice).json()), 1)
        self.assertEqual(self.client.get("/api/cases", headers=self.bob).json(), [])
        self.assertEqual(self.client.get(f"/api/cases/{case_id}", headers=self.bob).status_code, 404)
        self.assertEqual(self.client.get(f"/api/cases/{case_id}", headers=self.alice).status_code, 200)

    def test_no_or_invalid_client_id_sees_nothing(self):
        case_id = self.client.post("/api/ask", data={"text": "no salary"}).json()["id"]
        self.client.post("/api/ask", data={"text": "x"}, headers=self.alice)
        for headers in ({}, {"X-Client-Id": "short"}, {"X-Client-Id": "bad id with spaces!!!!"}):
            self.assertEqual(self.client.get("/api/cases", headers=headers).json(), [])
            self.assertEqual(self.client.get(f"/api/cases/{case_id}", headers=headers).status_code, 404)

    def test_admin_is_closed_to_remote_hosts_without_token(self):
        # TestClient connects as host "testclient", i.e. not from this machine.
        self.assertEqual(self.client.get("/api/admin/stats").status_code, 401)
        self.assertEqual(self.client.get("/api/admin/cases").status_code, 401)
        self.assertEqual(self.client.delete("/api/admin/cases/1").status_code, 401)
        with patch.object(main, "LOCAL_HOSTS", {"testclient"}):
            self.assertEqual(self.client.get("/api/admin/stats").status_code, 200)

    def test_oversized_upload_is_rejected(self):
        with patch.object(config, "MAX_UPLOAD_BYTES", 1000):
            r = self.client.post(
                "/api/ask",
                data={"text": "see file"},
                files={"file": ("big.pdf", b"%PDF" + b"0" * 2000, "application/pdf")},
            )
            self.assertEqual(r.status_code, 413)
            r = self.client.post("/api/transcribe", files={"audio": ("a.webm", b"0" * 2000, "audio/webm")})
            self.assertEqual(r.status_code, 413)


def fake_embed(texts, is_query=False):
    """Deterministic bag-of-words vectors, standing in for Gemini embeddings."""
    vectors = []
    for text in texts:
        v = [0.0] * 64
        for word in re.findall(r"\w+", text.lower()):
            v[int(hashlib.md5(word.encode()).hexdigest(), 16) % 64] += 1.0
        vectors.append(v)
    return vectors


class SearchIndexTests(unittest.TestCase):
    """The JSON embedding index: built once, reused, rebuilt when knowledge changes."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.kb = root / "knowledge"
        self.kb.mkdir()
        (self.kb / "wages.md").write_text(
            "---\ntitle: Unpaid wages\nsource: SAMADHAN\nurl: https://samadhan.labour.gov.in/\n---\n"
            "If your employer has not paid your salary wages, file a complaint on SAMADHAN.",
            encoding="utf-8",
        )
        (self.kb / "injury.md").write_text(
            "---\ntitle: Injury at work\nsource: ESIC\nurl: https://www.esic.gov.in/\n---\n"
            "If you are hurt or injured at work, get treatment and claim compensation.",
            encoding="utf-8",
        )
        patch.object(config, "KNOWLEDGE_DIR", self.kb).start()
        patch.object(config, "DATA_DIR", root / "data").start()
        patch.object(config, "EMBED_BACKEND", "gemini").start()
        self.embed = patch("app.rag._embed_gemini", side_effect=fake_embed).start()
        rag.reset_cache()

    def tearDown(self):
        patch.stopall()
        rag.reset_cache()
        self.tmp.cleanup()

    def test_retrieves_most_similar_chunk(self):
        top = rag.retrieve("my employer has not paid my salary", k=2)
        self.assertEqual(top[0]["doc"], "wages")
        self.assertEqual(top[0]["url"], "https://samadhan.labour.gov.in/")
        self.assertGreater(top[0]["score"], top[1]["score"])
        top = rag.retrieve("I was injured at work", k=1)
        self.assertEqual(top[0]["doc"], "injury")

    def test_index_is_saved_and_reused(self):
        rag.retrieve("salary")
        self.assertTrue((config.DATA_DIR / "index-gemini.json").exists())
        rag.reset_cache()  # new process: loads from disk, embeds only the query
        self.embed.reset_mock()
        rag.retrieve("salary")
        self.assertEqual(self.embed.call_count, 1)
        self.assertEqual(len(self.embed.call_args.args[0]), 1)

    def test_index_rebuilds_when_knowledge_changes(self):
        rag.retrieve("salary")
        (self.kb / "fraud.md").write_text("---\ntitle: Job fraud\n---\nFake job agents ask for money.")
        rag.reset_cache()
        self.assertEqual(rag.retrieve("fake job agent money", k=1)[0]["doc"], "fraud")

    def test_missing_key_raises_embedding_error(self):
        patch.stopall()
        patch.object(config, "KNOWLEDGE_DIR", self.kb).start()
        patch.object(config, "DATA_DIR", Path(self.tmp.name) / "data").start()
        patch.object(config, "EMBED_BACKEND", "gemini").start()
        patch.object(config, "GEMINI_API_KEY", "").start()
        rag.reset_cache()
        with self.assertRaises(rag.EmbeddingError):
            rag.retrieve("salary")

    def test_empty_query(self):
        self.assertEqual(rag.retrieve("   "), [])
        self.embed.assert_not_called()


class GeminiCallTests(unittest.TestCase):
    """Thinking is turned off for speed, and dropped if the model rejects it."""

    def setUp(self):
        from app import llm

        self.llm = llm
        patch.object(config, "GEMINI_API_KEY", "test-key").start()
        patch.object(llm, "_thinking_supported", True).start()
        self.calls = []

    def tearDown(self):
        patch.stopall()

    def _fake_client(self, reject_thinking):
        calls = self.calls

        class Models:
            def generate_content(self, model, contents, config):
                calls.append(config.thinking_config)
                if reject_thinking and config.thinking_config is not None:
                    raise RuntimeError("400 INVALID_ARGUMENT: thinking_budget is not supported")
                return type("R", (), {"text": json.dumps(GOOD_ANSWER)})()

        return type("C", (), {"models": Models()})()

    def test_sends_zero_thinking_budget(self):
        with patch.object(self.llm, "_client", return_value=self._fake_client(False)):
            out = self.llm.generate_guidance("no salary", "en", CHUNKS)
        self.assertEqual(out["crisis_type"], "unpaid_wages")
        self.assertEqual(self.calls[0].thinking_budget, 0)

    def test_retries_without_thinking_when_rejected(self):
        with patch.object(self.llm, "_client", return_value=self._fake_client(True)):
            out = self.llm.generate_guidance("no salary", "en", CHUNKS)
        self.assertEqual(out["crisis_type"], "unpaid_wages")
        self.assertIsNotNone(self.calls[0])
        self.assertIsNone(self.calls[1])
        self.assertFalse(self.llm._thinking_supported)


class GeminiBusyTests(unittest.TestCase):
    """'High demand' errors are retried, then the fallback model is used."""

    def setUp(self):
        from app import llm

        self.llm = llm
        patch.object(config, "GEMINI_API_KEY", "test-key").start()
        patch.object(config, "GEMINI_MODEL", "main-model").start()
        patch.object(config, "GEMINI_FALLBACK_MODELS", ["backup-model"]).start()
        patch.object(llm, "_thinking_supported", True).start()
        self.sleep = patch("app.llm.time.sleep").start()
        self.models_called = []

    def tearDown(self):
        patch.stopall()

    def _client(self, busy_models):
        called = self.models_called

        class Busy(Exception):
            code = 503

        class Models:
            def generate_content(self, model, contents, config):
                called.append(model)
                if model in busy_models:
                    raise Busy("503 UNAVAILABLE. This model is currently experiencing high demand.")
                return type("R", (), {"text": json.dumps(GOOD_ANSWER)})()

        return type("C", (), {"models": Models()})()

    def test_busy_main_model_falls_back(self):
        with patch.object(self.llm, "_client", return_value=self._client({"main-model"})):
            out = self.llm.generate_guidance("no salary", "en", CHUNKS)
        self.assertEqual(out["crisis_type"], "unpaid_wages")
        self.assertEqual(self.models_called, ["main-model"] * 3 + ["backup-model"])
        self.assertEqual(self.sleep.call_count, 2)

    def test_all_busy_raises_busy(self):
        with patch.object(self.llm, "_client", return_value=self._client({"main-model", "backup-model"})):
            with self.assertRaises(self.llm.GuidanceError) as ctx:
                self.llm.generate_guidance("no salary", "en", CHUNKS)
        self.assertTrue(ctx.exception.busy)

    def test_auth_error_is_not_retried(self):
        class Models:
            def generate_content(self, model, contents, config):
                raise RuntimeError("400 API key not valid")

        with patch.object(self.llm, "_client", return_value=type("C", (), {"models": Models()})()):
            with self.assertRaises(self.llm.GuidanceError) as ctx:
                self.llm.generate_guidance("x", "en", CHUNKS)
        self.assertFalse(ctx.exception.busy)
        self.sleep.assert_not_called()

    def test_api_returns_503_busy(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch.object(config, "DB_PATH", Path(tmp.name) / "b.db").start()
        patch.object(config, "DATA_DIR", Path(tmp.name)).start()
        patch("app.main.retrieve", return_value=CHUNKS).start()
        patch("app.main.generate_guidance", side_effect=self.llm.GuidanceError("busy", busy=True)).start()
        with TestClient(main.app) as client:
            r = client.post("/api/ask", data={"text": "x"})
        self.assertEqual((r.status_code, r.json()["detail"]), (503, "busy"))


class BrokenFallbackTests(GeminiBusyTests):
    def test_broken_fallback_still_reports_busy(self):
        class Models:
            def generate_content(self, model, contents, config):
                if model == "main-model":
                    raise RuntimeError("503 UNAVAILABLE high demand")
                raise RuntimeError("404 NOT_FOUND model backup-model")

        with patch.object(self.llm, "_client", return_value=type("C", (), {"models": Models()})()):
            with self.assertRaises(self.llm.GuidanceError) as ctx:
                self.llm.generate_guidance("x", "en", CHUNKS)
        self.assertTrue(ctx.exception.busy)
