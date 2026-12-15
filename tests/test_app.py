from app import analyse, examples
import unittest


class Checks(unittest.TestCase):
    def test_reports(self):
        data = {k: analyse(q)["rows"] for k, q in examples.items()}
        self.assertEqual(data["quality"][0][1], 541909)
        self.assertEqual(data["quality"][1][1], 135080)
        self.assertEqual(len(data["month"]), 13)
        for k in ("country", "product"):
            self.assertAlmostEqual(sum(v for _, v in data[k]), sum(v for _, v in data["month"]), 2)
        self.assertAlmostEqual(sum(v for _, v in data["drivers"]), 354517.03, 2)
        self.assertTrue(all(v >= 0 for _, v in data["cancel"]))


if __name__ == "__main__":
    unittest.main()
