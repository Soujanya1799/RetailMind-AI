import json, unittest
from pathlib import Path
from contextlib import closing
import analyst
from app import analyse


class Predictions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads(Path("snapshot.json").read_text())

    def test_totals(self):
        with closing(analyst.connect()) as db:
            v = db.execute(
                """select sum(pence) from lines where InvoiceNo not like 'C%' and Quantity>0 and UnitPrice>0 and InvoiceDate >= '2010-12-06' and InvoiceDate<'2011-12-05'"""
            ).fetchone()[0]
        self.assertAlmostEqual(sum(self.d["sales"]["actual"]), v / 100, 2)

    def test_horizons(self):
        self.assertEqual(len(self.d["products"]), 5)
        for r in [self.d["sales"], *self.d["products"].values()]:
            self.assertEqual(len(r["forecast"]), 13)
            self.assertEqual(len(r["actual"]), 52)
            self.assertEqual(min(r["errors"], key=lambda k: r["errors"][k][0]), r["winner"])
            mae = sum(abs(x - y) for x, y in zip(r["actual"][39:], r["test"])) / 13
            self.assertAlmostEqual(mae, r["errors"][r["winner"]][1], 3)
            self.assertAlmostEqual(sum(r["shap"]), r["xgb"], delta=max(0.01, r["xgb"] * 0.0001))

    def test_risk(self):
        r = self.d["risk"]
        self.assertEqual(sum(x[1] for x in r["segments"]), len(r["records"]))
        self.assertEqual(len(set(x[0] for x in r["records"])), len(r["records"]))
        self.assertTrue(all(0 <= x[-1] <= 1 for x in r["records"]))

    def test_baskets(self):
        self.assertTrue(all(x[0] != x[2] and x[4] >= 40 and 0 < x[5] <= 1 for x in self.d["rules"]))

    def test_sidebar(self):
        self.assertEqual(len(analyse("Forecast sales")["rows"]), 13)
        self.assertEqual(len(analyse("Show unusual invoices")["rows"]), len(self.d["flags"]))
        self.assertEqual(
            len(analyse("Show inactivity risk")["rows"]), len(self.d["risk"]["records"])
        )
