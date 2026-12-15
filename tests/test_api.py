"""V2 item 7: FastAPI OpenAPI backend (parallel to app.py UI server)."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import connections
import memory
import rag
import sandbox

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_POLICY = ROOT / "examples" / "return_policy.md"


class FastApiBackend(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.chdir(ROOT)
        # Import after chdir so api module helpers see project files.
        from api import app

        cls.app = app

    def setUp(self):
        connections.reset_registry_for_tests()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        rag_dir = Path(self._tmpdir.name) / "rag"
        mem_dir = Path(self._tmpdir.name) / "memory"
        rag_dir.mkdir()
        mem_dir.mkdir()
        self._env = patch.dict(
            os.environ,
            {
                "RETAIL_RAG_DIR": str(rag_dir),
                "RETAIL_MEMORY_DIR": str(mem_dir),
                "RETAIL_RAG_FORCE_HASH": "1",
                "RETAIL_MEMORY_FORCE_HASH": "1",
                "OLLAMA_MODEL": "",
            },
            clear=False,
        )
        self._env.start()
        self.addCleanup(self._env.stop)
        rag._loaded = False
        rag.reset_store(persist=True)
        memory.reset_store()
        for token in list(sandbox._sessions):
            sandbox.drop_session(token)
        self.client = TestClient(self.app)

    def tearDown(self):
        rag.reset_store(persist=True)
        rag._loaded = False
        memory.reset_store()
        connections.reset_registry_for_tests()
        for token in list(sandbox._sessions):
            sandbox.drop_session(token)

    def test_openapi_and_health(self):
        openapi = self.client.get("/openapi.json")
        self.assertEqual(openapi.status_code, 200)
        schema = openapi.json()
        self.assertEqual(schema["info"]["title"], "RetailMind API")
        paths = schema["paths"]
        for route in (
            "/health",
            "/ask",
            "/sandbox/load",
            "/connections/list",
            "/rag/ask",
            "/memory/list",
        ):
            self.assertIn(route, paths)

        docs = self.client.get("/docs")
        self.assertEqual(docs.status_code, 200)

        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        body = health.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["api"], "fastapi")
        self.assertGreaterEqual(body["connections"], 1)

        config = self.client.get("/config")
        self.assertEqual(config.status_code, 200)
        self.assertIn("markets", config.json())

    def test_ask_and_overview(self):
        ask = self.client.post("/ask", json={"q": "Show monthly gross sales", "model": ""})
        self.assertEqual(ask.status_code, 200)
        data = ask.json()
        self.assertNotIn("error", data)
        self.assertGreaterEqual(len(data.get("rows") or []), 1)

        overview = self.client.post(
            "/overview",
            json={"start": "2011-11-01", "end": "2011-11-30", "country": ""},
        )
        self.assertEqual(overview.status_code, 200)
        self.assertNotIn("error", overview.json())

        bad = self.client.post("/ask", json={"q": "x", "model": "not-a-model"})
        self.assertEqual(bad.status_code, 400)

    def test_dataset_sandbox(self):
        loaded = self.client.post("/sandbox/load", json={"path": "sample.csv"})
        self.assertEqual(loaded.status_code, 200)
        session = loaded.json()
        self.assertNotIn("error", session)
        token = session["token"]
        self.assertTrue(token)

        meta = self.client.get("/sandbox", params={"token": token})
        self.assertEqual(meta.status_code, 200)
        self.assertIn("schema", meta.json())

        answer = self.client.post(
            "/sandbox/ask",
            json={"token": token, "q": "Top 5 Region by sum of Revenue", "model": ""},
        )
        self.assertEqual(answer.status_code, 200)
        rows = answer.json()
        self.assertNotIn("error", rows)
        self.assertTrue(rows.get("sql") or rows.get("rows") is not None)

        dropped = self.client.post("/sandbox/drop", json={"token": token})
        self.assertEqual(dropped.status_code, 200)

    def test_connections_uci(self):
        listing = self.client.get("/connections/list")
        self.assertEqual(listing.status_code, 200)
        ids = [c["id"] for c in listing.json()["connections"]]
        self.assertIn("uci", ids)
        for conn in listing.json()["connections"]:
            self.assertNotIn("password", conn)

        schema = self.client.get("/connections/uci/schema")
        self.assertEqual(schema.status_code, 200)
        self.assertEqual(schema.json()["schema"]["tables"][0]["name"], "lines")

        probe = self.client.get("/connections/uci/test")
        self.assertEqual(probe.status_code, 200)
        self.assertTrue(probe.json().get("ok", True) or "ok" in probe.json())

        answer = self.client.post(
            "/connections/ask",
            json={"id": "uci", "q": "Top 3 Country by sum of Quantity", "model": ""},
        )
        self.assertEqual(answer.status_code, 200)
        self.assertNotIn("error", answer.json())

    def test_rag_and_memory(self):
        ingested = self.client.post(
            "/rag/ingest",
            json={"path": str(SAMPLE_POLICY.relative_to(ROOT))},
        )
        self.assertEqual(ingested.status_code, 200)
        self.assertNotIn("error", ingested.json())

        listed = self.client.get("/rag/list")
        self.assertEqual(listed.status_code, 200)
        docs = listed.json().get("documents")
        self.assertTrue(isinstance(docs, list) and len(docs) >= 1)

        asked = self.client.post(
            "/rag/ask",
            json={"q": "What is the return window for electronics?", "model": ""},
        )
        self.assertEqual(asked.status_code, 200)
        rag_body = asked.json()
        self.assertNotIn("error", rag_body)
        text = (rag_body.get("answer") or "").lower()
        self.assertIn("14", text)
        self.assertTrue(rag_body.get("citations"))

        remembered = self.client.post(
            "/memory/remember",
            json={
                "q": "Germany orders early",
                "insight": "Germany led early-series order volume in the demo.",
                "source": "manual",
            },
        )
        self.assertEqual(remembered.status_code, 200)
        self.assertNotIn("error", remembered.json())

        mem_list = self.client.get("/memory/list")
        self.assertEqual(mem_list.status_code, 200)
        self.assertGreaterEqual(len(mem_list.json().get("memories") or []), 1)

        search = self.client.post("/memory/search", json={"q": "Germany orders"})
        self.assertEqual(search.status_code, 200)
        self.assertGreaterEqual(len(search.json().get("memories") or []), 1)

        cleared = self.client.post("/memory/clear")
        self.assertEqual(cleared.status_code, 200)


if __name__ == "__main__":
    unittest.main()
