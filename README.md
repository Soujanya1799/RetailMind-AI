# RetailMind
**A local retail analyst with inspectable SQL, multi-step investigations and model evaluation.**

RetailMind answers questions about 541,909 transactions from the UCI Online Retail dataset. It can compare two months, trace a change to individual markets or stock codes, reconcile the totals and export a management report. Use the rules engine on its own or add Qwen through Ollama.

[Quick start](#quick-start) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [Deployment](docs/DEPLOYMENT.md) · [Demo](docs/DEMO.md) · [Verification](docs/VERIFICATION.md) · [Interview guide](docs/INTERVIEW.md) · [Model results](evidence/comparison.csv)

![RetailMind dashboard showing monthly gross sales and market rankings](docs/screens/overview.png)

## Quick start

Extract the complete archive. Use Python 3.12 with internet for initial package installation. On Windows double-click **StartOffline.cmd** for the model-free demo. Alternatively, from the project root in PowerShell:

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
~~~

On macOS or Linux:

~~~bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
~~~

Open [RetailMind](http://127.0.0.1:8765). The first run restores a read-only analytics database from the included compressed copy. Stop with Ctrl+C. For containers use `docker compose up --build` from the same directory.

**Optional AI on Windows.** Install and start Ollama. Use StartAI.cmd for Qwen 2.5 1.5B or Start7B.cmd for Qwen 2.5 7B. Start just one launcher. The model is downloaded on first use. The sidebar selector assumes the selected model is already installed. No cloud inference key is required.

## Try a three-turn analysis

1. Ask “Show the top 10 products by revenue”.
2. Follow with “Now show only Germany”.
3. Ask “Compare it with France”. The matching table keeps Germany's ranking and fetches the same French codes. POST means postage.

Open **EDA & investigations** to compare October and November 2011. Gross sales rose £354,517.03 (+30.7%). Sales invoice count rose from 2,040 to 2,769 while average order value fell from £566.17 to £545.14. Inspect the SQL and verification steps, then open **Reports** to reproduce the comparison.

[Sample PDF](examples/RetailMind.pdf) · [Editable PowerPoint](examples/RetailMind.pptx) · [Excel workbook](examples/RetailMind.xlsx)

## What the system does

| Workspace | Implementation | Boundary |
| --- | --- | --- |
| Overview and chat | Parameterised SQLite queries, structured model plans and browser-local context | Overview filters and chat scope are independent |
| Investigations | Sequential LangGraph supervisor, planning, sales, quality, attribution and critic steps | Two complete months, all markets, gross sales |
| File explorer | Browser-side CSV and first-sheet XLSX aggregation | No LLM access to uploaded files |
| Predictions | Time-based evaluation, segmentation, risk scoring, anomalies and basket pairs | Precomputed historical scenarios |
| Reports | PDF, PPTX and XLSX from the same snapshot | Qwen can rank verified findings. Templates supply the wording |
| Monitor | Timing, token usage, SQL outcomes, checks and benchmark results | Targeted checks cannot establish general factual accuracy |

## What the benchmark showed

| Method | Exact initial plans | Correct final answers | Median seconds |
| --- | ---: | ---: | ---: |
| Offline rules | N/A | 8/8 | 0.23 |
| Qwen 2.5 1.5B | 5/8 | 8/8 | 3.18 |
| Qwen 2.5 7B | 6/8 | 8/8 | 9.41 |

The same eight rule-covered questions ran on Linux CPU. Final scoring requires an exact plan and agreement with an independent Python aggregation. The larger model got one more initial plan right. Rules corrected three smaller-model plans and two larger-model plans. These results say little about open-ended questions. See [evaluation methodology](docs/FEATURES.md) and [interrupted attempts](evidence/attempts/).

For the sales forecast a four-week mean won validation but underestimated the held-out 13-week sales total by **40.8%**. The backtest and its limitations are visible alongside the projection.

## Verify and extend

Run these commands using the installed environment, with OLLAMA_MODEL unset.

~~~bash
python -m unittest discover -v
python benchmark.py
python evaluate.py offline
~~~

The 50-question benchmark and the eight-case comparison are separate. To rerun models, see [deployment and testing](docs/DEPLOYMENT.md). To retrain use the optional training-requirements.txt and train.py. The full training stack is unnecessary for viewing results.

| Location | Purpose |
| --- | --- |
| app.py, dashboard.py, analyst.py | HTTP routes, KPIs and validated SQL |
| team.py, conversation.py, eda.py | Investigation workflow, context and statistics |
| train.py, insights.py, snapshot.json | Training and saved predictions |
| reports.py, report_api.py | Report composition, preview and downloads |
| telemetry.py, evaluate.py | Monitoring and model evaluation |
| web/, tests/, docs/ | Browser UI, regression tests and guides |
| data/, evidence/, examples/ | Dataset, benchmark evidence and sample outputs |

## Scope and data

Local, single-user portfolio software. The HTTP server lacks authentication and tenant separation. Keep it on loopback. Browser chat storage and operational metrics are separate. Do not include personal data when recording demos.

D. Chen (2015), [Online Retail](https://doi.org/10.24432/C5BW33), UCI, CC BY 4.0. Coverage runs from 1 December 2010 to 9 December 2011. See [attribution and changes](NOTICE.md).

**Author:** Soujanya Kelaginamani · [GitHub](https://github.com/Soujanya1799)
