"""V2 item 5: MCP tool handlers (stdlib; SDK optional)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import connections
import mcp_tools
import rag
import sandbox


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_POLICY = ROOT / "examples" / "return_policy.md"


def _parse(raw: str) -> dict:
    data = json.loads(raw)
    assert isinstance(data, dict)
    return data


class McpToolHandlers(unittest.TestCase):
    def setUp(self):
        connections.reset_registry_for_tests()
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
        for token in list(sandbox._sessions):
            sandbox.drop_session(token)

    def tearDown(self):
        rag.reset_store(persist=True)
        rag._loaded = False
        connections.reset_registry_for_tests()
        for token in list(sandbox._sessions):
            sandbox.drop_session(token)

    def test_tool_catalog(self):
        names = mcp_tools.tool_names()
        for expected in (
            "health",
            "list_connections",
            "inspect_schema",
            "ask_sql",
            "sandbox_load",
            "rag_ingest",
            "rag_ask",
            "rag_summary",
        ):
            self.assertIn(expected, names)
        for item in mcp_tools.TOOL_DEFS:
            self.assertIn("inputSchema", item)
            self.assertEqual(item["inputSchema"]["type"], "object")

    def test_health_and_list_connections(self):
        health = _parse(mcp_tools.call_tool("health"))
        self.assertTrue(health["ok"])
        self.assertEqual(health["status"], "ok")
        self.assertTrue(health["ledger"])
        self.assertGreaterEqual(health["connections"], 1)

        listing = _parse(mcp_tools.call_tool("list_connections"))
        self.assertTrue(listing["ok"])
        ids = [c["id"] for c in listing["connections"]]
        self.assertIn("uci", ids)
        for conn in listing["connections"]:
            self.assertNotIn("password", conn)

    def test_uci_schema_and_ask_sql(self):
        schema = _parse(mcp_tools.call_tool("inspect_schema", {"connection_id": "uci"}))
        self.assertTrue(schema["ok"])
        self.assertEqual(schema["source"], "connection")
        self.assertEqual(schema["schema"]["tables"][0]["name"], "lines")

        answer = _parse(
            mcp_tools.call_tool(
                "ask_sql",
                {"question": "Top 3 Country by sum of Quantity", "connection_id": "uci"},
            )
        )
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["source"], "connection")
        self.assertEqual(answer["rows"][0][0], "United Kingdom")
        self.assertIn("SELECT", answer["sql"][0])
        self.assertIn("?", answer["sql"][0])

    def test_sandbox_load_and_ask(self):
        loaded = _parse(mcp_tools.call_tool("sandbox_load", {"path": "sample.csv"}))
        self.assertTrue(loaded["ok"])
        token = loaded["token"]
        self.assertTrue(token)
        self.assertGreaterEqual(loaded["schema"]["table_count"], 1)

        schema = _parse(mcp_tools.call_tool("inspect_schema", {"sandbox_token": token}))
        self.assertEqual(schema["source"], "sandbox")

        answer = _parse(
            mcp_tools.call_tool(
                "ask_sql",
                {
                    "question": "Top 5 Region by sum of Revenue",
                    "sandbox_token": token,
                },
            )
        )
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["source"], "sandbox")
        self.assertTrue(answer["rows"])
        self.assertIn("SELECT", answer["sql"][0])

    def test_ask_sql_rejects_both_targets(self):
        err = _parse(
            mcp_tools.call_tool(
                "ask_sql",
                {
                    "question": "Top 1 Country by sum of Quantity",
                    "connection_id": "uci",
                    "sandbox_token": "deadbeef",
                },
            )
        )
        self.assertFalse(err["ok"])
        self.assertIn("either", err["error"].lower())

    def test_rag_ingest_ask_summary(self):
        ingested = _parse(
            mcp_tools.call_tool("rag_ingest", {"path": "examples/return_policy.md"})
        )
        self.assertTrue(ingested["ok"])
        self.assertEqual(ingested["document"]["filename"], "return_policy.md")
        self.assertGreater(ingested["document"]["chunks"], 0)
        self.assertIn("summary", ingested["note"].lower())

        asked = _parse(
            mcp_tools.call_tool(
                "rag_ask",
                {"question": "What is the return window for electronics?"},
            )
        )
        self.assertTrue(asked["ok"])
        self.assertIn("14 days", asked["answer"])
        self.assertTrue(asked["citations"])

        summary = _parse(mcp_tools.call_tool("rag_summary"))
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["documents"], 1)
        self.assertEqual(summary["items"][0]["filename"], "return_policy.md")

    def test_rag_ingest_text_and_unknown_tool(self):
        ingested = _parse(
            mcp_tools.call_tool(
                "rag_ingest",
                {
                    "text": "Holiday overtime requires manager approval before the shift.",
                    "filename": "ot.txt",
                },
            )
        )
        self.assertTrue(ingested["ok"])
        asked = _parse(
            mcp_tools.call_tool(
                "rag_ask", {"question": "Is manager approval required for overtime?"}
            )
        )
        self.assertIn("manager approval", asked["answer"].lower())

        missing = _parse(mcp_tools.call_tool("not_a_real_tool"))
        self.assertFalse(missing["ok"])
        self.assertIn("Unknown tool", missing["error"])

    def test_default_ask_uses_uci(self):
        answer = _parse(
            mcp_tools.call_tool(
                "ask_sql", {"question": "Top 2 Country by sum of Quantity"}
            )
        )
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["connection_id"], "uci")


class McpServerOptionalSdk(unittest.TestCase):
    def test_fastmcp_builds_when_installed(self):
        try:
            import mcp  # noqa: F401
        except ImportError:
            self.skipTest("mcp package not installed")
        import mcp_server

        server = mcp_server._build_fastmcp()
        self.assertIsNotNone(server)
        # Tool names registered on the FastMCP instance.
        tools = getattr(server, "_tool_manager", None)
        if tools is not None and hasattr(tools, "list_tools"):
            listed = tools.list_tools()
            names = {t.name for t in listed}
            for name in mcp_tools.tool_names():
                self.assertIn(name, names)


if __name__ == "__main__":
    unittest.main()
