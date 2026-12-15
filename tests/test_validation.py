import unittest, os
from unittest.mock import patch
import analyst as a


class Validation(unittest.TestCase):
    def test_correction(self):
        with (
            patch.dict(os.environ, OLLAMA_MODEL="mock"),
            patch.object(a, "model_plan", return_value=a.DEFAULT),
        ):
            r = a.ask("Monthly orders in Germany")
            self.assertIn("correction", r["mode"])
            self.assertEqual(r["rows"][0], ["2010-12", 30])

    def test_repair(self):
        states = [dict(a.DEFAULT, group="bad"), dict(a.DEFAULT, metric="orders", country="Spain")]
        with (
            patch.dict(os.environ, OLLAMA_MODEL="mock"),
            patch.object(a, "model_plan", side_effect=states) as m,
        ):
            result = a.ask("Spanish invoice tally")
            self.assertEqual(m.call_count, 2)
            self.assertIn("retry", result["mode"])

    def test_bounds(self):
        for kw in [
            dict(group="unknown"),
            dict(metric="profit"),
            dict(limit=True),
            dict(country="Atlantis"),
            dict(period="2011-13"),
            dict(inactive_months=13),
            dict(over_gbp=-1),
            dict(extra=123),
        ]:
            with self.subTest(**kw), self.assertRaises(ValueError):
                a.compile_sql(dict(plan=dict(a.DEFAULT, **kw), countries=["France"]))

    def test_clarify(self):
        for q in [
            "Show orders in May",
            "Top products",
            "Profit by country",
            "Sales or orders",
            "Orders in 2020",
        ]:
            with self.subTest(q=q), self.assertRaises(ValueError):
                a.ask(q)

    def test_read_only(self):
        db = a.connect()
        try:
            self.assertEqual(db.execute("PRAGMA query_only").fetchone(), (1,))
        finally:
            db.close()
