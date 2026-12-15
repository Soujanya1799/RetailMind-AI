import unittest, json, io, os
from unittest.mock import patch
import analyst as a
from app import analyse


class Dynamic(unittest.TestCase):
    def test_customer(self):
        result = analyse(
            "Identify the top 10 customers who purchased more than £5,000 worth of products but have not made any purchases in the last three months."
        )
        db = a.connect()
        expected = db.execute("""SELECT CAST(CustomerID AS INTEGER),SUM(pence)
        FROM lines WHERE Quantity>0 AND UnitPrice>0 AND InvoiceNo NOT LIKE 'C%' AND CustomerID IS NOT NULL
        GROUP BY CustomerID HAVING SUM(pence)>500000 AND SUM(InvoiceDate>='2011-09-09')=0
        ORDER BY 2 DESC,1 LIMIT 10""").fetchall()
        db.close()
        self.assertEqual(result["rows"], [[str(k), v / 100] for k, v in expected])

    def test_filtered(self):
        d = analyse("Top 5 products in France in November 2011 by sales")
        self.assertEqual(d["rows"][0], ["23084", 2737.12])
        self.assertNotIn("France", d["sql"][0])
        self.assertEqual(len(d["rows"]), 5)

    def test_month(self):
        self.assertEqual(analyse("Monthly orders in Germany")["rows"][0], ["2010-12", 30])

    def test_invalid(self):
        for q in [
            "profit by country",
            "Top 123 products",
            "sales in 2025",
            "sales in Atlantis",
            "sales or orders",
            "delete from lines",
            "sales in May",
        ]:
            with self.subTest(q=q), self.assertRaises(ValueError):
                analyse(q)

    def test_model(self):
        with patch.dict(os.environ, OLLAMA_MODEL="stub"):
            for group in ["product", "unknown"]:
                plan = dict(a.DEFAULT, group=group, limit=5, country="France", period="2011-11")
                response = io.BytesIO(json.dumps({"response": json.dumps(plan)}).encode())
                with patch(
                    "urllib.request.urlopen",
                    side_effect=lambda *args, **kw: io.BytesIO(response.getvalue()),
                ):
                    if group == "product":
                        self.assertEqual(analyse("ranking")["rows"][0][0], "23084")
                    else:
                        with self.assertRaises(ValueError):
                            analyse("ranking")
