from unittest import TestCase
from dashboard import overview


class Overview(TestCase):
    def test_month(self):
        d = overview("2011-11-01", "2011-11-30", "France")
        self.assertEqual(d["products"][0][:2], ["23084", 2737.12])
        self.assertEqual(d["grain"], "Daily")
        for key in ["series", "markets", "products"]:
            self.assertAlmostEqual(sum(r[1] for r in d[key]), d["total"], 2)

    def test_all(self):
        d = overview("2010-12-01", "2011-12-09", "")
        self.assertEqual(d["n"], 530104)
        self.assertEqual(d["total"], 10666684.54)

    def test_invalid(self):
        for args in [("2011-11-01", "2011-09-01", ""), ("2011-01-01", "2011-01-05", "Unknown")]:
            with self.assertRaises(ValueError):
                overview(*args)
