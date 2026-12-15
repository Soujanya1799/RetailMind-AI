"""V2 item 4: business-document RAG (separate from SQL analytics)."""

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import rag


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "return_policy.md"


class RagStore(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._env = patch.dict(
            os.environ,
            {
                "RETAIL_RAG_DIR": self._tmpdir.name,
                "RETAIL_RAG_FORCE_HASH": "1",
                "OLLAMA_MODEL": "",
            },
            clear=False,
        )
        self._env.start()
        self.addCleanup(self._env.stop)
        rag._loaded = False
        rag.reset_store(persist=True)

    def tearDown(self):
        rag.reset_store(persist=True)
        rag._loaded = False

    def test_ingest_md_and_extractive_ask(self):
        info = rag.ingest_path(SAMPLE)
        self.assertIn("document", info)
        self.assertGreater(info["document"]["chunks"], 0)
        self.assertEqual(info["embedder"], "hash-tfidf")

        result = rag.ask("What is the return window for electronics?")
        self.assertIn("14 days", result["answer"])
        self.assertTrue(result["citations"])
        self.assertIn("[", result["answer"])
        self.assertEqual(result["mode"], "extractive")
        self.assertIn("not from retail.db", result["note"].lower())

    def test_txt_b64_roundtrip(self):
        text = (
            "Warehouse overtime policy.\n\n"
            "Associates may request overtime after 40 hours in a week. "
            "Supervisor approval is required before the shift starts. "
            "Unapproved overtime is unpaid except where law requires otherwise."
        )
        payload = base64.b64encode(text.encode()).decode()
        info = rag.ingest_b64("overtime.txt", payload)
        result = rag.ask("Is supervisor approval required for overtime?")
        self.assertIn("Supervisor approval", result["answer"])
        self.assertEqual(info["document"]["filename"], "overtime.txt")

    def test_rejects_unsupported_and_limits(self):
        with self.assertRaises(ValueError):
            rag.ingest_bytes("photo.png", b"\x89PNG")
        with self.assertRaises(ValueError):
            rag.ingest_bytes("huge.txt", b"x" * (rag.MAX_BYTES + 1))
        with self.assertRaises(ValueError):
            rag.ask("")

    def test_drop_and_clear(self):
        info = rag.ingest_path(SAMPLE)
        doc_id = info["document"]["id"]
        listed = rag.list_documents()
        self.assertEqual(len(listed["documents"]), 1)
        rag.drop_document(doc_id)
        self.assertEqual(rag.list_documents()["documents"], [])
        rag.ingest_path(SAMPLE)
        rag.reset_store()
        self.assertEqual(rag.status()["documents"], 0)

    def test_uci_sql_untouched(self):
        from analyst import ask as uci_ask

        before = uci_ask("Monthly orders in Germany")["rows"][0]
        rag.ingest_path(SAMPLE)
        rag.ask("What is the apparel return window?")
        after = uci_ask("Monthly orders in Germany")["rows"][0]
        self.assertEqual(before, after)
        self.assertEqual(before, ["2010-12", 30])

    def test_sandbox_still_separate(self):
        import sandbox

        rag.ingest_path(SAMPLE)
        info = sandbox.load_path(ROOT / "sample.csv")
        try:
            rows = sandbox.ask(info["token"], "Top 5 Region by sum of Revenue")["rows"]
            self.assertEqual(rows[0][0], "South")
            doc_answer = rag.ask("electronics return window")
            self.assertNotIn("sql", doc_answer)
            self.assertIn("citations", doc_answer)
        finally:
            sandbox.drop_session(info["token"])

    def test_http_routes(self):
        from app import Handler
        from io import BytesIO

        class Fake(Handler):
            def __init__(self, path="/docs/list", body=b""):
                self.path = path
                self.headers = {
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body)),
                }
                self.wfile = BytesIO()
                self.rfile = BytesIO(body)
                self.response_code = None
                self._payloads = []

            def send_response(self, code):
                self.response_code = code

            def send_header(self, *a):
                pass

            def end_headers(self):
                pass

            def send_error(self, code, msg=None):
                self.response_code = code

            def log_message(self, *a):
                pass

        h = Fake("/docs/list")
        h.do_GET()
        self.assertEqual(h.response_code, 200)
        body = json.loads(h.wfile.getvalue().decode())
        self.assertIn("documents", body)

        payload = json.dumps(
            {
                "filename": "demo.md",
                "text": "Refunds for defective toasters are issued within three days.",
            }
        ).encode()
        h = Fake("/docs/ingest", payload)
        h._process()
        self.assertEqual(h.response_code, 200)
        ingested = json.loads(h.wfile.getvalue().decode())
        self.assertIn("document", ingested)

        ask_body = json.dumps({"q": "toaster refund timing", "model": ""}).encode()
        h = Fake("/docs/ask", ask_body)
        h._process()
        self.assertEqual(h.response_code, 200)
        answered = json.loads(h.wfile.getvalue().decode())
        self.assertIn("three days", answered["answer"].lower())
        self.assertTrue(answered["citations"])

    def test_pdf_optional(self):
        try:
            from pypdf import PdfWriter  # type: ignore
        except Exception:
            self.skipTest("pypdf not installed")
        from io import BytesIO

        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        # pypdf blank pages have no text — use a text-bearing approach via page merge if needed.
        # For a reliable smoke test, ingest MD instead when blank PDF has no text.
        buf = BytesIO()
        writer.write(buf)
        with self.assertRaises(ValueError):
            rag.ingest_bytes("empty.pdf", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
