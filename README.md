# RetailMind AI

**Autonomous Multi-Agent Data Analytics Platform** for e-commerce BI.

Ask retail questions in natural language — no SQL or Python required. Built for portfolio demos of GenAI / agentic analytics on the [UCI Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail) dataset (CC BY 4.0, ~541,909 transactions, Dec 2010–Dec 2011, GBP).

> Core path runs **fully offline** with a rule-based planner. Optional [Ollama](https://ollama.com) + Qwen improves planning when available and never blocks the demo.

## Features (phases 1–10)

| Phase | Capability |
|------:|------------|
| 1 | SQLite retail DB + data-quality report |
| 2 | Constrained Text-to-SQL (structured plans → parameterised SQL only) |
| 3 | LangGraph multi-agent flow (supervisor, planning, quality, sales/country/product, critic, reporting) with sequential fallback |
| 4 | Autonomous EDA (profiling, missing values, outliers) |
| 5 | Intent-aware Plotly charts |
| 6 | Monthly sales forecast + anomaly detection |
| 7 | Agent memory + critic self-correction |
| 8 | HTML / CSV / Excel report export |
| 9 | Planner benchmark suite (≥50 questions) + LLM hooks |
| 10 | FastAPI dashboard, GitHub Actions CI, this README |

## Architecture

```mermaid
flowchart TD
  A[User question] --> B[Supervisor / LangGraph]
  B --> C[Planning Agent]
  C --> D{LLM available?}
  D -->|Yes| E[Ollama / Qwen JSON plan]
  D -->|No| F[Rule planner]
  E --> G[Plan validator]
  F --> G
  G --> H[Parameterised SQL builder]
  H --> I[SQLite]
  I --> J[Sales / Country / Product agents]
  J --> K[Critic + memory]
  K --> L[Visualisation]
  K --> M[HTML / CSV report]
```

**Security note:** the model never supplies executable SQL. Planners emit a JSON `QueryPlan`; only the builder emits bound-parameter `SELECT` statements.

## Quick start (cloud / Linux)

```bash
# Clone
git clone https://github.com/Soujanya1799/RetailMind-AI.git
cd RetailMind-AI

python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e .

# Verify packaged DB checksum and decompress (~67MB SQLite)
sha256sum -c data/CHECKSUMS.sha256
python scripts/prepare_data.py --decompress-only

# Tests (no LLM required)
RETAILMIND_USE_LLM=never pytest -q

# Dashboard
RETAILMIND_USE_LLM=never python -m retailmind.cli serve
# open http://127.0.0.1:8000
```

Ask from the CLI:

```bash
python -m retailmind.cli ask "Why did sales change from October to November 2011?"
```

### Optional local LLM

```bash
ollama pull qwen2.5:1.5b
export RETAILMIND_USE_LLM=auto   # or always
export OLLAMA_MODEL=qwen2.5:1.5b
python -m retailmind.cli serve
```

## Data packaging

| Artefact | Role |
|----------|------|
| `data/retail.db.gz` | Packaged SQLite (~15MB compressed, 541,909 rows) |
| `data/CHECKSUMS.sha256` | Integrity check for the gzip archive |
| `scripts/prepare_data.py` | Decompress, or `--download` rebuild from UCI |

The raw Excel workbook is **not** tracked (see `.gitignore`). Rebuild with:

```bash
python scripts/prepare_data.py --download
```

Citation: Daqing Chen, Sai Laing Sain, Kun Guo. *Online Retail*. UCI Machine Learning Repository, 2015. https://doi.org/10.24432/C5BW33

## Demo questions

- Why did sales change Oct→Nov 2011? Which countries/products drove it?
- Top inactive customers as of 9 Dec 2011
- Top 5 products in France in November 2011
- Forecast sales / find anomalous months
- Run exploratory data analysis

## Project layout

```
retailmind/
  api/           FastAPI app + routes
  agents/        LangGraph / sequential multi-agent orchestration
  analytics/     EDA, Plotly, forecast, anomalies
  db/            SQLite bootstrap + schema
  sql/           Rule/LLM planners, validator, parameterised builder
  llm/           Optional Ollama client
  reports/       HTML/CSV/Excel export
  eval/          Benchmark suite
  dashboard/     UI templates + static assets
scripts/prepare_data.py
tests/
.github/workflows/ci.yml
```

## API sketch

- `GET /` — dashboard
- `GET /api/health` — status
- `POST /api/ask` — `{question, prefer_llm, use_agents}`
- `GET /api/eda` · `/api/forecast` · `/api/anomalies` · `/api/quality`
- `POST /api/export/html` · `/api/export/csv`

## License

Application code: MIT (see `LICENSE`). Dataset: CC BY 4.0 (UCI Online Retail).
