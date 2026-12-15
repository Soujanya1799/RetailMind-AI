import unittest, zipfile, io
import reports


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = reports.build({})

    def test_reconcile(self):
        self.assertAlmostEqual(self.r["delta"], 354517.03, 2)
        self.assertAlmostEqual(
            sum(r[-1] for r in self.r["sheets"]["Changes"][1:]), self.r["delta"], 2
        )

    def test_range(self):
        for p in [dict(a="2011-11", b="2011-10"), dict(b="2011-12"), dict(market="Unlisted")]:
            with self.assertRaises(ValueError):
                reports.build(p)

    def test_markets(self):
        r = reports.build(dict(market="France", turns=[{"q": "Example", "message": "Answer"}]))
        self.assertNotIn("Models", r["sheets"])
        self.assertEqual(r["sheets"]["Conversation"][1][2], "Answer")
        self.assertEqual(r["sheets"]["Changes"][0][0], "Stock code")

    def test_archive(self):
        z = zipfile.ZipFile(io.BytesIO(reports.export(self.r, "zip")))
        self.assertEqual(len(z.namelist()), 3)
        self.assertTrue(z.read("RetailMind.pdf").startswith(b"%PDF"))
        for ext in ["pptx", "xlsx"]:
            with zipfile.ZipFile(io.BytesIO(z.read("RetailMind." + ext))) as f:
                self.assertIsNone(f.testzip())
                if ext == "xlsx":
                    self.assertEqual(
                        len([p for p in f.namelist() if p.startswith("xl/charts/chart")]), 3
                    )
                else:
                    self.assertEqual(
                        len([p for p in f.namelist() if p.startswith("ppt/slides/slide")]), 6
                    )
