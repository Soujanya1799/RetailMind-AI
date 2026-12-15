# Release verification

- Clean Python 3.12 Linux virtual environment. Runtime dependencies installed from requirements.txt. pip check reported no broken requirements.
- Clean Git index export. The restored database matched its SHA-256. All 52 unittest cases passed, including HTTP, checksum, report, evaluation and conversation checks. The separate offline regression returned 50/50 correct answers on the supported templates.
- Chromium exercised Overview, a three-turn Germany–France comparison, the sample CSV aggregation, EDA, Reports, Predictions and Monitor. The HTTP smoke test included PDF export and telemetry.
- A live Qwen 2.5 1.5B query through Ollama and LangGraph returned stock code 23084 at £2,737.12 for France in November 2011.
- Docker Compose 2.39.4 validated default and AI configurations. Actionlint 1.7.7 validated the workflow. The environment lacked a Docker engine. No image or container was executed here. Windows launchers and hosted GitHub Actions remain unverified.
- The two-model measurements are retained from Phase 9. They describe a limited test set and are separate from this release's offline tests.
