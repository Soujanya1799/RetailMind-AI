from unittest import TestCase
from unittest.mock import patch, Mock
import os, sqlite3
from app import analyse
from conversation import respond


@patch.dict(os.environ, OLLAMA_MODEL="")
class Memory(TestCase):
    def setUp(self):
        self.memory = {}

    def send(self, q):
        r = respond(q, self.memory, analyse)
        self.memory = r["memory"]
        return r

    def test_comparison(self):
        self.send("Show the top 10 products by revenue")
        left = self.send("Now show only Germany")
        r = self.send("Compare it with France")
        self.assertEqual([row[:2] for row in r["aligned"]], left["rows"])
        db = sqlite3.connect("file:retail.db?mode=ro", uri=True)
        for k, x, y, d in r["aligned"]:
            v = db.execute(
                "SELECT coalesce(sum(pence),0) FROM lines WHERE Country='France' AND StockCode=? AND InvoiceNo NOT LIKE 'C%' AND Quantity>0 AND UnitPrice>0",
                (k,),
            ).fetchone()[0]
            self.assertEqual(v / 100, y)
            self.assertAlmostEqual(y - x, d, 2)
        db.close()

    def test_clarify(self):
        self.assertIn("clarify", self.send("Top products by revenue"))
        self.send("5")
        self.send("Only Germny")
        self.send("yes")
        self.send("In November")
        p = self.send("2011")["plan"]
        self.assertEqual((p["country"], p["period"], p["limit"]), ("Germany", "2011-11", 5))

    def test_bad_followup(self):
        self.send("Monthly orders in France")
        with self.assertRaises(ValueError):
            self.send("Only Atlantis")
        self.assertEqual(self.send("In 2011")["plan"]["country"], "France")

    def test_clear_after_switch(self):
        self.send("Monthly orders in France")
        self.send("Show unusual invoices")
        with self.assertRaises(ValueError):
            self.send("Only Spain")

    def test_isolation(self):
        self.send("Monthly orders in France")
        with self.assertRaises(ValueError):
            respond("Only Germany", {}, analyse)
        self.assertEqual(self.send("Only Italy")["plan"]["country"], "Italy")

    def test_lock(self):
        fn = Mock(side_effect=[sqlite3.OperationalError("database is locked"), {"rows": []}])
        self.assertTrue(respond("sales", {}, fn)["recovered"])
        self.assertEqual(fn.call_count, 2)

    def test_stop_retry(self):
        fn = Mock(side_effect=sqlite3.OperationalError("database is locked"))
        with self.assertRaises(sqlite3.OperationalError):
            respond("sales", {}, fn)
        self.assertEqual(fn.call_count, 2)

    def test_validation(self):
        with self.assertRaises(ValueError):
            respond("Only Italy", dict(plan={"group": "fake"}), analyse)

    def test_model_failure(self):
        with patch.dict(os.environ, OLLAMA_MODEL="test"):
            r = respond(
                "Monthly sales in France", {}, Mock(side_effect=RuntimeError("Ollama offline"))
            )
            self.assertIn("offline recovery", r["mode"])
            self.assertEqual(r["plan"]["country"], "France")
