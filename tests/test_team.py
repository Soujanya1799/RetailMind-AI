import unittest, os
from unittest.mock import patch
import team
from app import analyse, examples


@patch.dict(os.environ, OLLAMA_MODEL="")
class Investigation(unittest.TestCase):
    def test_both(self):
        r = analyse(examples["drivers"])
        self.assertEqual([x[0] for x in r["trace"]], list(team.WORK))
        for rows in r["views"].values():
            self.assertAlmostEqual(sum(x[1] for x in rows), 354517.03, 2)
        self.assertEqual(r["views"]["product"][0], ["23084", 22299.85])

    def test_routing(self):
        for dim in team.DIMS:
            r = analyse("Compare sales in November and September 2011 by " + dim)
            self.assertEqual(list(r["views"]), [dim])
            self.assertEqual(r["plan"]["months"], ["2011-09", "2011-11"])

    def test_stop(self):
        for q in [
            "Compare sales in October and December 2011",
            "Compare France sales in July and August 2011",
            "Compare orders in October and November 2011",
            "Compare sales in June and June 2011",
        ]:
            with self.assertRaises(ValueError):
                analyse(q)

    def test_corruption(self):
        with self.assertRaisesRegex(ValueError, "withheld"):
            team.critic(
                dict(
                    dims=["country"],
                    totals=[("a", 20), ("b", 30)],
                    groups={"country": [("x", 20, 31, 11)]},
                )
            )
