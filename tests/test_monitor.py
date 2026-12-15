import unittest, tempfile, os, json, io, sqlite3
from unittest.mock import patch
from pathlib import Path
import telemetry as m, analyst
from app import analyse


@patch.dict(os.environ, OLLAMA_MODEL="")
class Monitor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(m, "DB", Path(tmp.name) / "test.db")
        p.start()
        self.addCleanup(p.stop)

    def test_privacy_and_sql(self):
        with m.request("/ask"):
            r = analyse("Monthly orders in Germany")
            m.check_result(r)
        event = m.dashboard()["events"][0]
        self.assertNotIn("Germany", json.dumps(event))
        self.assertGreater(event["sql"], 0)
        self.assertIn("execute", [a[0] for a in event["agents"]])

    def test_mismatch(self):
        with self.assertRaises(ValueError), m.request("/chat"):
            m.check_result({"aligned": [["a", 100, 50, 100]]})
        e = m.dashboard()["events"][0]
        self.assertEqual((e["badchecks"], e["status"]), (1, "rejected"))

    def test_sql_error(self):
        with self.assertRaises(sqlite3.Error), m.request("/ask"):
            with m.closing(analyst.connect()) as db:
                db.execute("SELECT 1 FROM missing_table")
        e = m.dashboard()["events"][0]
        self.assertEqual(e["failed_sql"], 1)
        self.assertNotIn("missing_table", str(e))

    def test_token_counts(self):
        with m.request("/ask"):
            with m.measure("model"):
                m.decode(io.StringIO('{"response":"{}","prompt_eval_count":33,"eval_count":12}'))
        e = m.dashboard()["events"][0]
        self.assertEqual((e["prompt"], e["output"], e["calls"]), (33, 12, 1))

    def test_scope(self):
        with self.assertRaises(ValueError):
            m.validate_scope(
                "show sales in france", dict(analyst.DEFAULT, country="Germany"), ["France"]
            )

    def test_step_checks(self):
        with m.request("/chat"):
            analyse("Compare sales in October and November 2011")
        e = m.dashboard()["events"][0]
        self.assertEqual(e["checks"], 4)
        self.assertEqual(len(e["agents"]), 7)

    def test_retention_and_isolation(self):
        with m.closing(m.connect()) as db, db:
            db.executemany("INSERT INTO events(data) VALUES (?)", [("{}",)] * 1000)
        with m.request("/ask"):
            m.note(status="clarify")
        with m.request("/chat"):
            pass
        rows = m.dashboard()["events"]
        self.assertEqual(len(rows), 1000)
        self.assertEqual([r["status"] for r in rows[:2]], ["ok", "clarify"])

    def test_rejection(self):
        with self.assertRaises(ValueError), m.request("/chat"):
            raise ValueError("private content")
        e = m.dashboard()["events"][0]
        self.assertEqual(e["status"], "rejected")
        self.assertNotIn("private content", str(e))
