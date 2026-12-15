import unittest, os
from unittest.mock import patch
import eda
from app import analyse


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, OLLAMA_MODEL=""):
            cls.d = analyse("Run EDA")["eda"]

    def test_audit(self):
        self.assertEqual(self.d["missing"]["Description"], 1454)
        self.assertEqual(self.d["missing"]["CustomerID"], 135080)
        self.assertEqual(self.d["quality"]["Repeated rows beyond first"], 5268)

    def test_bins(self):
        self.assertEqual(sum(self.d["bins"]), 530104)
        self.assertEqual(self.d["stats"]["Line value (£)"]["median"], 9.90)
        self.assertAlmostEqual(
            self.d["gross"], sum(x[1] for x in analyse("Show monthly gross sales")["rows"]), 2
        )

    def test_outliers(self):
        self.assertEqual(eda.describe([1, 1, 2, 3, 50])["flags"], 1)
        self.assertEqual(eda.quantile([1, 2, 3, 4], 0.25), 1.75)

    def test_correlations(self):
        self.assertEqual(len(self.d["links"]), 3)
        for _, _, r in self.d["links"]:
            self.assertTrue(-1 <= r <= 1)

    def test_permutation(self):
        self.assertEqual(eda.compare([("United Kingdom", 100), ("France", 100)])["p"], 1)
        self.assertEqual(self.d["test"]["uk"] + self.d["test"]["other"], 4330)
