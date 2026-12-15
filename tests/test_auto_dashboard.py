"""V2 item 3: auto dashboard after sandbox upload."""

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import auto_dashboard
import sandbox


ROOT = Path(__file__).resolve().parents[1]


class AutoDashboard(unittest.TestCase):
    def tearDown(self):
        for token in list(sandbox._sessions):
            sandbox.drop_session(token)

    def test_sample_csv_roles_kpis_and_charts(self):
        info = sandbox.load_path(ROOT / "sample.csv")
        self.assertIn("dashboard", info)
        dash = info["dashboard"]
        self.assertEqual(dash["table"], "data")

        roles = {c["name"]: c["role"] for c in dash["profile"]["columns"]}
        self.assertEqual(roles["Month"], "date")
        self.assertEqual(roles["Region"], "categorical")
        self.assertEqual(roles["Revenue"], "numeric")

        kpi_ids = [k["id"] for k in dash["kpis"]]
        self.assertIn("rows", kpi_ids)
        self.assertIn("sum_Revenue", kpi_ids)
        self.assertIn("mean_Revenue", kpi_ids)
        self.assertIn("distinct_Region", kpi_ids)
        rows_kpi = next(k for k in dash["kpis"] if k["id"] == "rows")
        self.assertEqual(rows_kpi["value"], 5)
        sum_kpi = next(k for k in dash["kpis"] if k["id"] == "sum_Revenue")
        self.assertAlmostEqual(sum_kpi["value"], 5700)

        chart_types = {c["type"] for c in dash["charts"]}
        self.assertIn("line", chart_types)
        self.assertIn("bar", chart_types)
        line = next(c for c in dash["charts"] if c["type"] == "line")
        self.assertEqual(line["x"], "Month")
        self.assertGreaterEqual(len(line["points"]), 2)
        bar = next(c for c in dash["charts"] if c["type"] == "bar")
        self.assertEqual(bar["x"], "Region")
        # South 1200+2200=3400, North 800+1500=2300
        by_region = {r[0]: r[1] for r in bar["points"]}
        self.assertAlmostEqual(by_region["South"], 3400)
        self.assertAlmostEqual(by_region["North"], 2300)

    def test_ask_still_works_after_dashboard(self):
        info = sandbox.load_path("sample.csv")
        self.assertTrue(info["dashboard"]["kpis"])
        result = sandbox.ask(info["token"], "Top 5 Region by sum of Revenue")
        self.assertEqual(result["rows"][0][0], "South")
        self.assertAlmostEqual(result["rows"][0][1], 3400)

    def test_dashboard_for_table_switch(self):
        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tmp:
            path = Path(tmp.name)
        try:
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE sales (Day TEXT, Store TEXT, Amount REAL)")
            db.executemany(
                "INSERT INTO sales VALUES (?, ?, ?)",
                [
                    ("2024-01-01", "A", 10),
                    ("2024-01-02", "B", 30),
                    ("2024-01-02", "A", 20),
                ],
            )
            db.execute("CREATE TABLE meta (Key TEXT, Value TEXT)")
            db.executemany(
                "INSERT INTO meta VALUES (?, ?)",
                [("owner", "demo"), ("region", "west")],
            )
            db.commit()
            db.close()
            info = sandbox.load_bytes("multi.sqlite", path.read_bytes())
            names = {t["name"] for t in info["schema"]["tables"]}
            self.assertEqual(names, {"meta", "sales"})
            # Default is first alphabetical table from inspect (meta).
            refreshed = sandbox.dashboard_for(info["token"], "sales")
            dash = refreshed["dashboard"]
            self.assertEqual(dash["table"], "sales")
            roles = {c["name"]: c["role"] for c in dash["profile"]["columns"]}
            self.assertEqual(roles["Day"], "date")
            self.assertEqual(roles["Amount"], "numeric")
            self.assertEqual(roles["Store"], "categorical")
            line = next(c for c in dash["charts"] if c["type"] == "line")
            points = {p[0]: p[1] for p in line["points"]}
            self.assertAlmostEqual(points["2024-01-02"], 50)
        finally:
            path.unlink(missing_ok=True)

    def test_classify_helpers(self):
        self.assertEqual(
            auto_dashboard.classify_column("Revenue", "REAL", [1, 2.5], 2, "number"),
            "numeric",
        )
        self.assertEqual(
            auto_dashboard.classify_column(
                "Month", "TEXT", ["2026-01", "2026-02"], 2, "text"
            ),
            "date",
        )
        self.assertEqual(
            auto_dashboard.classify_column(
                "Region", "TEXT", ["North", "South"], 2, "text"
            ),
            "categorical",
        )

    def test_get_session_includes_dashboard(self):
        info = sandbox.load_path("sample.csv")
        again = sandbox.get_session(info["token"])
        self.assertIn("dashboard", again)
        self.assertEqual(again["dashboard"]["table"], "data")
        self.assertEqual(again["dashboard"]["kpis"][0]["id"], "rows")


if __name__ == "__main__":
    os.environ.pop("OLLAMA_MODEL", None)
    unittest.main()
