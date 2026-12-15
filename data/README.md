# Packaged data

| File | Description |
|------|-------------|
| `retail.db.gz` | Compressed SQLite build of UCI Online Retail (`lines` table, 541,909 rows) |
| `CHECKSUMS.sha256` | SHA-256 of `retail.db.gz` |

Decompress:

```bash
sha256sum -c data/CHECKSUMS.sha256
python scripts/prepare_data.py --decompress-only
```

Rebuild from UCI (downloads Excel; not committed):

```bash
python scripts/prepare_data.py --download
```

**License:** CC BY 4.0 — Daqing Chen, Sai Laing Sain, Kun Guo. *Online Retail*. UCI Machine Learning Repository, 2015. https://doi.org/10.24432/C5BW33
