"""V2 item 6: semantic long-term memory (embeddings + SQLite)."""

import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import memory


ROOT = Path(__file__).resolve().parents[1]


class MemoryStore(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._env = patch.dict(
            os.environ,
            {
                "RETAIL_MEMORY_DIR": self._tmpdir.name,
                "RETAIL_MEMORY_FORCE_HASH": "1",
                "OLLAMA_MODEL": "",
            },
            clear=False,
        )
        self._env.start()
        self.addCleanup(self._env.stop)
        memory._loaded = False
        memory.reset_store()

    def tearDown(self):
        memory.reset_store()
        memory._loaded = False

    def test_remember_and_retrieve(self):
        memory.remember(
            "Top countries by sales",
            "United Kingdom leads gross sales; Germany and France follow in Europe.",
            source="manual",
            title="Country ranking",
        )
        memory.remember(
            "Sandbox region revenue",
            "South region tops revenue on the uploaded sample CSV.",
            source="sandbox",
            title="Region revenue",
        )
        hits = memory.retrieve(
            "Which European countries lead sales — United Kingdom or Germany?"
        )["memories"]
        self.assertTrue(hits)
        self.assertIn("United Kingdom", hits[0]["insight"])
        # Near-duplicate question should also rank the country memory highly.
        again = memory.retrieve("Top countries by sales")["memories"]
        self.assertTrue(again)
        self.assertEqual(again[0]["source"], "manual")
        self.assertEqual(memory.status()["memories"], 2)
        self.assertEqual(memory.status()["embedder"], "hash-tfidf")

    def test_remember_from_sql_result(self):
        result = {
            "title": "Top 5 Region by sum of Revenue",
            "scope": "Top 5 Region by sum of Revenue",
            "note": "Sandbox aggregates only.",
            "rows": [["South", 1200], ["North", 900], ["West", 700]],
            "sql": ["SELECT ..."],
        }
        stored = memory.remember_from_result(
            "Top 5 Region by sum of Revenue", result, source="sandbox"
        )
        self.assertIsNotNone(stored)
        listed = memory.list_memories()
        self.assertEqual(listed["total"], 1)
        self.assertIn("South", listed["memories"][0]["insight"])

    def test_enrich_attaches_recalled_and_stores(self):
        memory.remember(
            "Germany monthly orders",
            "Germany had 30 orders in December 2010 on the UCI ledger.",
            source="uci_ask",
            title="Germany orders",
        )
        result = {
            "title": "Monthly orders in Germany",
            "scope": "Monthly orders in Germany",
            "note": "Validated SQL.",
            "rows": [["2010-12", 30], ["2011-01", 16]],
            "sql": ["SELECT ..."],
        }
        out = memory.enrich_result(
            "How many orders did Germany have?", result, source="uci_ask"
        )
        self.assertTrue(out["recalled"])
        self.assertIn("memory_stored", out)
        self.assertIn("Recalled memories", out.get("note", ""))
        self.assertEqual(memory.status()["memories"], 2)

    def test_skips_errors_and_rag_answers(self):
        self.assertIsNone(
            memory.remember_from_result("x", {"error": "nope"}, source="uci")
        )
        self.assertIsNone(
            memory.remember_from_result(
                "policy",
                {
                    "answer": "14 days",
                    "citations": [{"n": 1}],
                    "title": "Document answer",
                },
                source="docs",
            )
        )
        self.assertEqual(memory.status()["memories"], 0)

    def test_drop_and_clear(self):
        stored = memory.remember(
            "Postage stock codes",
            "POST appears in product rankings and is postage not merchandise.",
            source="uci_chat",
        )
        mid = stored["memory"]["id"]
        memory.drop_memory(mid)
        self.assertEqual(memory.list_memories()["total"], 0)
        memory.remember(
            "France sales",
            "France ranks among top European markets by gross sales.",
            source="uci",
        )
        memory.clear_all()
        self.assertEqual(memory.status()["memories"], 0)

    def test_failed_ask_still_recalls(self):
        """Planner failures should still surface related memories."""
        from app import Handler

        class Fake(Handler):
            def __init__(self, path, body=b""):
                self.path = path
                self.headers = {
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body)),
                }
                self.wfile = BytesIO()
                self.rfile = BytesIO(body)
                self.response_code = None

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

        def post(path, payload):
            body = json.dumps(payload).encode()
            h = Fake(path, body)
            h._process()
            return json.loads(h.wfile.getvalue().decode())

        first = post("/ask", {"q": "Monthly orders in Germany", "model": ""})
        self.assertIn("memory_stored", first)
        second = post(
            "/ask",
            {"q": "How many German orders early in the series?", "model": ""},
        )
        self.assertIn("error", second)
        self.assertTrue(second.get("recalled"))
        self.assertIn("Recalled memories", second.get("note", ""))

    def test_uci_sql_untouched(self):
        from analyst import ask as uci_ask

        before = uci_ask("Monthly orders in Germany")["rows"][0]
        memory.remember(
            "Germany orders",
            "Germany monthly orders peak early in the series.",
            source="manual",
        )
        memory.retrieve("Germany orders")
        after = uci_ask("Monthly orders in Germany")["rows"][0]
        self.assertEqual(before, after)
        self.assertEqual(before, ["2010-12", 30])

    def test_sandbox_still_works(self):
        import sandbox

        info = sandbox.load_path(ROOT / "sample.csv")
        try:
            rows = sandbox.ask(info["token"], "Top 5 Region by sum of Revenue")["rows"]
            self.assertEqual(rows[0][0], "South")
            memory.enrich_result(
                "Top 5 Region by sum of Revenue",
                {
                    "title": "Top 5 Region by sum of Revenue",
                    "rows": rows,
                    "note": "ok",
                    "scope": "q",
                },
                source="sandbox",
            )
            self.assertGreaterEqual(memory.status()["memories"], 1)
        finally:
            sandbox.drop_session(info["token"])

    def test_http_routes(self):
        from app import Handler

        class Fake(Handler):
            def __init__(self, path="/memory/list", body=b""):
                self.path = path
                self.headers = {
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body)),
                }
                self.wfile = BytesIO()
                self.rfile = BytesIO(body)
                self.response_code = None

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

        memory.remember(
            "UK sales lead",
            "United Kingdom dominates UCI gross sales totals.",
            source="manual",
        )
        h = Fake("/memory/list")
        h.do_GET()
        self.assertEqual(h.response_code, 200)
        listed = json.loads(h.wfile.getvalue().decode())
        self.assertGreaterEqual(listed.get("total", 0), 1)

        body = json.dumps({"q": "Who leads sales in the UK market?"}).encode()
        h2 = Fake("/memory/search", body)
        h2._process()
        self.assertEqual(h2.response_code, 200)
        searched = json.loads(h2.wfile.getvalue().decode())
        self.assertTrue(searched.get("memories"))

        body3 = json.dumps({"all": True}).encode()
        h3 = Fake("/memory/clear", body3)
        h3._process()
        self.assertEqual(h3.response_code, 200)
        cleared = json.loads(h3.wfile.getvalue().decode())
        self.assertEqual(cleared.get("memories"), 0)


if __name__ == "__main__":
    unittest.main()
