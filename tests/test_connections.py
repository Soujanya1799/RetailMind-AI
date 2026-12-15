"""V2 item 2: multiple database connections (SQLite + mocked MSSQL)."""

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import connections
import sandbox


ROOT = Path(__file__).resolve().parents[1]


def _make_sqlite(path: Path, table: str, rows: list[tuple]):
    db = sqlite3.connect(path)
    db.execute(f'CREATE TABLE "{table}" (Category TEXT, Units INTEGER)')
    db.executemany(f'INSERT INTO "{table}" VALUES (?, ?)', rows)
    db.commit()
    db.close()


class MultiSqliteConnections(unittest.TestCase):
    def setUp(self):
        connections.reset_registry_for_tests()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmpdir.name)
        # Place DBs under project tree so relative paths work when we copy names,
        # or use absolute paths (allowed for operator-configured connections).
        self.db_a = self.dir / "alpha.sqlite"
        self.db_b = self.dir / "beta.sqlite"
        _make_sqlite(self.db_a, "sales", [("East", 10), ("West", 4), ("East", 6)])
        _make_sqlite(self.db_b, "inventory", [("A", 1), ("B", 5), ("B", 2)])

    def tearDown(self):
        connections.reset_registry_for_tests()
        self._tmpdir.cleanup()
        for token in list(sandbox._sessions):
            sandbox.drop_session(token)

    def test_list_includes_uci(self):
        listing = connections.list_connections()
        ids = [c["id"] for c in listing["connections"]]
        self.assertIn("uci", ids)
        uci = next(c for c in listing["connections"] if c["id"] == "uci")
        self.assertTrue(uci["builtin"])
        self.assertEqual(uci["driver"], "sqlite")

    def test_two_sqlite_connections_independent_asks(self):
        a = connections.add_connection(
            dict(id="alpha", name="Alpha", driver="sqlite", path=str(self.db_a))
        )
        b = connections.add_connection(
            dict(id="beta", name="Beta", driver="sqlite", path=str(self.db_b))
        )
        self.assertTrue(a["tested"])
        self.assertTrue(b["tested"])

        ra = connections.ask("alpha", "Top 2 Category by sum of Units")
        self.assertEqual(ra["rows"][0], ["East", 16])
        self.assertIn("?", ra["sql"][0])
        self.assertIn("connection:alpha", ra["mode"])

        rb = connections.ask("beta", "Top 2 Category by sum of Units")
        self.assertEqual(rb["rows"][0], ["B", 7])
        self.assertEqual(rb["rows"][1], ["A", 1])

        # Switching back still hits alpha.
        ra2 = connections.ask("alpha", "Count rows by Category")
        counts = {r[0]: r[1] for r in ra2["rows"]}
        self.assertEqual(counts["East"], 2)
        self.assertEqual(counts["West"], 1)

    def test_uci_schema_and_ask(self):
        info = connections.inspect_schema("uci")
        self.assertEqual(info["schema"]["tables"][0]["name"], "lines")
        result = connections.ask("uci", "Top 3 Country by sum of Quantity")
        self.assertEqual(result["rows"][0][0], "United Kingdom")
        self.assertIn("SELECT", result["sql"][0])

    def test_password_never_in_public_list(self):
        connections.add_connection(
            dict(
                id="wh",
                name="Warehouse",
                driver="mssql",
                host="127.0.0.1",
                database="Demo",
                user="sa",
                password="super-secret",
                password_env="RETAIL_CONN_WH_PASSWORD",
            )
        )
        listing = connections.list_connections()
        wh = next(c for c in listing["connections"] if c["id"] == "wh")
        dumped = json.dumps(wh)
        self.assertNotIn("super-secret", dumped)
        self.assertTrue(wh["password_configured"])
        self.assertEqual(wh["password_env"], "RETAIL_CONN_WH_PASSWORD")

    def test_persist_omits_password(self):
        path = self.dir / "connections.local.json"
        with patch.dict(os.environ, {"RETAIL_CONNECTIONS_FILE": str(path)}):
            connections.reset_registry_for_tests()
            connections.add_connection(
                dict(
                    id="wh",
                    name="Warehouse",
                    driver="mssql",
                    host="127.0.0.1",
                    database="Demo",
                    user="sa",
                    password="do-not-write",
                    password_env="RETAIL_CONN_WH_PASSWORD",
                ),
                persist=True,
            )
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("do-not-write", text)
            data = json.loads(text)
            self.assertEqual(data["connections"][0]["password_env"], "RETAIL_CONN_WH_PASSWORD")
            self.assertNotIn("password", data["connections"][0])

    def test_sandbox_upload_still_works(self):
        info = sandbox.load_path(ROOT / "sample.csv")
        result = sandbox.ask(info["token"], "Top 5 Region by sum of Revenue")
        self.assertEqual(result["rows"][0][0], "South")

    def test_cannot_remove_uci(self):
        with self.assertRaises(ValueError):
            connections.remove_connection("uci")


class MockedMssql(unittest.TestCase):
    def setUp(self):
        connections.reset_registry_for_tests()

    def tearDown(self):
        connections.reset_registry_for_tests()

    def test_mssql_compile_uses_brackets_and_top(self):
        schema = dict(
            tables=[
                dict(
                    name="Sales",
                    row_count=3,
                    physical=dict(schema="dbo", table="Sales"),
                    columns=[
                        dict(name="Region", kind="text", samples=["East"], values=["East", "West"]),
                        dict(name="Revenue", kind="number", samples=["10"], values=[]),
                    ],
                )
            ]
        )
        plan = dict(
            table="Sales",
            metric="sum",
            measure="Revenue",
            group="Region",
            filter_col="",
            filter_val="",
            limit=5,
        )
        sql, args = connections.compile_sql(plan, schema, "mssql")
        self.assertIn("[Region]", sql)
        self.assertIn("TOP (5)", sql)
        self.assertIn("[dbo].[Sales]", sql)
        self.assertNotIn("LIMIT", sql)
        self.assertEqual(args, [])

    def test_mssql_ask_with_mocked_driver(self):
        class FakeCursor:
            def __init__(self):
                self._rows = []
                self._last = ""

            def execute(self, sql, args=()):
                self._last = sql
                low = sql.lower()
                if "information_schema.tables" in low:
                    self._rows = [("dbo", "Sales")]
                elif "information_schema.columns" in low:
                    self._rows = [("Region", "nvarchar"), ("Revenue", "int")]
                elif "count(*)" in low:
                    self._rows = [(2,)]
                elif "distinct" in low:
                    self._rows = [("East",), ("West",)]
                elif "top" in low and "select top" in low.replace("\n", " "):
                    # sample rows or aggregate
                    if " as value" in low or "as value" in low:
                        self._rows = [("East", 30), ("West", 10)]
                    else:
                        self._rows = [("East", 10), ("West", 10)]
                elif "select 1" in low:
                    self._rows = [(1,)]
                else:
                    self._rows = []

            def fetchone(self):
                return self._rows[0] if self._rows else None

            def fetchall(self):
                return list(self._rows)

        class FakeConn:
            def cursor(self):
                return FakeCursor()

            def close(self):
                pass

        fake_mod = MagicMock()
        fake_mod.connect.return_value = FakeConn()
        # Make type(db).__module__ contain pymssql for param style.
        FakeConn.__module__ = "pymssql"

        with patch.dict("sys.modules", {"pymssql": fake_mod}):
            connections.add_connection(
                dict(
                    id="mssql_demo",
                    name="MSSQL Demo",
                    driver="mssql",
                    host="127.0.0.1",
                    database="RetailDemo",
                    user="sa",
                    password="test-password",
                    driver_lib="pymssql",
                )
            )
            # Bypass real connect for inspect/ask by patching connect().
            with patch.object(connections, "connect", return_value=FakeConn()):
                info = connections.inspect_schema("mssql_demo")
                self.assertEqual(info["schema"]["tables"][0]["name"], "Sales")
                result = connections.ask("mssql_demo", "Top 5 Region by sum of Revenue")
                self.assertEqual(result["rows"][0][0], "East")
                self.assertIn("TOP (5)", result["sql"][0])


if __name__ == "__main__":
    unittest.main()
