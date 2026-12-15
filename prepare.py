import pandas as pd, sqlite3, zipfile, urllib.request, hashlib, os
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
url = "https://archive.ics.uci.edu/static/public/352/online+retail.zip"
if not Path("retail.zip").exists():
    urllib.request.urlretrieve(url, "retail.zip")
if (
    hashlib.sha256(Path("retail.zip").read_bytes()).hexdigest()
    != "f5385cbb54bbebf7196389109c6b0621faab0c304e3702548165e71c84aede8b"
):
    raise ValueError("Unexpected UCI archive checksum")
with zipfile.ZipFile("retail.zip") as z:
    with z.open("Online Retail.xlsx") as f:
        df = pd.read_excel(f, dtype={"InvoiceNo": str, "StockCode": str})
if (
    len(df) != 541909
    or df.InvoiceDate.min().strftime("%F") != "2010-12-01"
    or df.InvoiceDate.max().strftime("%F") != "2011-12-09"
):
    raise ValueError("Unexpected dataset")
print(df.isna().sum(), df.duplicated().sum())
df["pence"] = (df.Quantity * df.UnitPrice * 100).round().astype("int64")
with sqlite3.connect("retail.db") as db:
    df.to_sql("lines", db, index=False, if_exists="replace", chunksize=10000)
    db.execute("create index bydate on lines(InvoiceDate)")
