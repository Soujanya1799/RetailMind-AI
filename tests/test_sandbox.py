"""V2 item 1: arbitrary dataset Text-to-SQL sandbox."""

import base64
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sandbox


ROOT = Path(__file__).resolve().parents[1]


class SandboxLoad(unittest.TestCase):
    def tearDown(self):
        # Drop leftover sessions from this process.
        for token in list(sandbox._sessions):
            sandbox.drop_session(token)

    def test_csv_schema_and_offline_ask(self):
        info = sandbox.load_path(ROOT / "sample.csv")
        self.assertIn("token", info)
        tables = info["schema"]["tables"]
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0]["name"], "data")
        names = [c["name"] for c in tables[0]["columns"]]
        self.assertEqual(names, ["Month", "Region", "Revenue"])
        kinds = {c["name"]: c["kind"] for c in tables[0]["columns"]}
        self.assertEqual(kinds["Revenue"], "number")
        self.assertEqual(kinds["Region"], "text")

        result = sandbox.ask(info["token"], "Top 5 Region by sum of Revenue")
        self.assertEqual(result["rows"][0][0], "South")
        self.assertAlmostEqual(result["rows"][0][1], 3400)
        self.assertIn("SELECT", result["sql"][0])
        self.assertIn("?", result["sql"][0])  # parameterised limit
        self.assertEqual(result["plan"]["metric"], "sum")
        self.assertEqual(result["plan"]["measure"], "Revenue")
        self.assertEqual(result["plan"]["group"], "Region")

        filtered = sandbox.ask(info["token"], "Average Revenue for South")
        self.assertEqual(filtered["plan"]["filter_col"], "Region")
        self.assertEqual(filtered["plan"]["filter_val"], "South")
        self.assertAlmostEqual(filtered["rows"][0][1], 1700)

    def test_count_by_month(self):
        info = sandbox.load_path("sample.csv")
        result = sandbox.ask(info["token"], "Count rows by Month")
        self.assertEqual(result["plan"]["metric"], "count")
        self.assertEqual(result["plan"]["group"], "Month")
        months = {r[0]: r[1] for r in result["rows"]}
        self.assertEqual(months["2026-02"], 2)
        self.assertEqual(months["2026-01"], 1)

    def test_sqlite_upload(self):
        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tmp:
            path = Path(tmp.name)
        try:
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE items (Category TEXT, Units INTEGER)")
            db.executemany(
                "INSERT INTO items VALUES (?, ?)",
                [("A", 3), ("B", 1), ("A", 2)],
            )
            db.commit()
            db.close()
            # Copy into project tree for path guard, or use load_bytes.
            raw = path.read_bytes()
            info = sandbox.load_bytes("items.sqlite", raw)
            result = sandbox.ask(info["token"], "Top 2 Category by sum of Units")
            self.assertEqual(result["rows"][0], ["A", 5])
            self.assertEqual(result["rows"][1], ["B", 1])
        finally:
            path.unlink(missing_ok=True)

    def test_rejects_path_escape(self):
        with self.assertRaises(ValueError):
            sandbox.load_path("/etc/passwd")

    def test_rejects_sql_injection_style_question(self):
        info = sandbox.load_path("sample.csv")
        with self.assertRaises(ValueError):
            sandbox.ask(info["token"], "delete from data")

    def test_uci_path_untouched(self):
        """Loading a sandbox must not alter the UCI retail.db connection story."""
        from analyst import ask as uci_ask

        before = uci_ask("Monthly orders in Germany")["rows"][0]
        info = sandbox.load_path("sample.csv")
        sandbox.ask(info["token"], "Count rows")
        after = uci_ask("Monthly orders in Germany")["rows"][0]
        self.assertEqual(before, after)
        self.assertEqual(before, ["2010-12", 30])

    def test_b64_roundtrip(self):
        raw = (ROOT / "sample.csv").read_bytes()
        info = sandbox.load_b64("sample.csv", base64.b64encode(raw).decode())
        self.assertEqual(info["schema"]["tables"][0]["row_count"], 5)

    def test_compile_whitelist(self):
        info = sandbox.load_path("sample.csv")
        schema = info["schema"]
        with self.assertRaises(ValueError):
            sandbox.compile_sql(
                dict(sandbox.DEFAULT, table="data", metric="sum", measure="not_a_col"),
                schema,
            )
        plan = dict(
            sandbox.DEFAULT,
            table="data",
            metric="sum",
            measure="Revenue",
            group="Region",
            limit=1,
        )
        sql, args = sandbox.compile_sql(plan, schema)
        self.assertNotIn("Revenue;", sql)
        self.assertEqual(args, [1])


class SandboxHttp(unittest.TestCase):
    def tearDown(self):
        for token in list(sandbox._sessions):
            sandbox.drop_session(token)

    def test_routes_via_handler(self):
        from app import Handler
        from io import BytesIO

        class Fake:
            def __init__(self, path, body):
                self.path = path
                self.headers = {
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body)),
                }
                self.rfile = BytesIO(body)
                self.wfile = BytesIO()
                self.status = None

            def send_response(self, code):
                self.status = code

            def send_header(self, *a):
                pass

            def end_headers(self):
                pass

            def send_error(self, code, message=None):
                self.status = code

            def send(self, data, mime):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(data)

        body = json.dumps({"path": "sample.csv"}).encode()
        req = Fake("/sandbox/load", body)
        Handler._process(req)
        self.assertEqual(req.status, 200)
        payload = json.loads(req.wfile.getvalue())
        self.assertIn("token", payload)
        self.assertNotIn("error", payload)
        self.assertIn("dashboard", payload)
        self.assertEqual(payload["dashboard"]["kpis"][0]["id"], "rows")

        dash_body = json.dumps(
            {"token": payload["token"], "table": "data"}
        ).encode()
        req_dash = Fake("/sandbox/dashboard", dash_body)
        Handler._process(req_dash)
        dash_payload = json.loads(req_dash.wfile.getvalue())
        self.assertEqual(dash_payload["dashboard"]["table"], "data")
        self.assertTrue(dash_payload["dashboard"]["charts"])

        ask_body = json.dumps(
            {"token": payload["token"], "q": "Count rows by Region", "model": ""}
        ).encode()
        req2 = Fake("/sandbox/ask", ask_body)
        Handler._process(req2)
        answer = json.loads(req2.wfile.getvalue())
        self.assertIn("rows", answer)
        self.assertEqual(answer["plan"]["group"], "Region")


if __name__ == "__main__":
    unittest.main()
