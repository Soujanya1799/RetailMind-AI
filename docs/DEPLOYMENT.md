# Deployment and verification

## Local start

Use the [quick start](../README.md). Run from a writable folder. The Python-only app serves a single user. Use Python 3.12 and choose one launcher. If port 8765 is busy, set `$env:RETAIL_PORT="8789"` in PowerShell and run `python app.py` using your installed environment. Browser-local chats are specific to the host, port and browser profile.

| Variable | Local default | Purpose |
| --- | --- | --- |
| RETAIL_BIND | 127.0.0.1 | Bind address. Container listens on its internal interface. |
| RETAIL_PORT | 8765 | Local server port or Compose host port |
| RETAIL_BROWSER | 1 | Set to 0 to suppress automatic browser launch |
| RETAIL_STATE_DIR | project root | Existing writable directory for monitor.sqlite |
| RETAIL_OLLAMA_URL | http://127.0.0.1:11434 | Local inference service |
| OLLAMA_MODEL | empty | Native Python default model |
| RETAIL_MODEL | empty | Compose setting mapped to OLLAMA_MODEL |

## Docker Compose

Run from the repository root. The default stack runs the analytics engine with no model. The multi-stage build restores the verified database. The container runs as an unprivileged user on a read-only filesystem, with a writable telemetry volume and temporary storage.

~~~bash
docker compose config --quiet
docker compose up -d --build --wait
python smoke.py
docker compose logs app
docker compose down
~~~

The smoke test performs an HTTP query and a PDF download and records anonymous local activity. For a custom host port pass the URL to smoke.py.

### Optional local AI

The AI profile uses a separate Ollama service and model volume. It does not reuse models installed on the host. Copy .env.example to .env and set RETAIL_MODEL=qwen2.5:1.5b. Start with the small model on a 16 GB Windows laptop. Pull just one model initially.

~~~bash
docker compose --profile ai up -d ollama
docker compose --profile ai exec ollama ollama pull qwen2.5:1.5b
docker compose --profile ai up -d --build --wait
docker compose --profile ai exec ollama ollama list
~~~

To use 7B, pull qwen2.5:7b, change RETAIL_MODEL in .env accordingly and recreate the app service. A blank RETAIL_MODEL enables rules by default. Keep one inference job active at a time. Stop with `docker compose --profile ai down`. Volumes survive shutdown. The model server has no host port mapping.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Missing ledger or checksum error | Extract the complete release including data/retail.db.gz. Reacquire the archive if damaged. Run python bootstrap.py. |
| Incorrect figures after changing the database | Restart to clear cached queries. The current tests and saved predictions target the original UCI dataset. |
| Model unavailable | Run ollama list on the correct host or container. Check that the model tag matches. Use rules until ready. |
| Browser history appears empty | Open the same 127.0.0.1 URL, port and browser profile. |
| Slow CPU inference | Use 1.5B or rules and inspect Monitor. Model startup affects the first request. |
| Report export error | Install report-requirements.txt and update the preview. |
| Docker commands unavailable | Use the native launcher. Container startup requires a working Docker engine. |

## GitHub Actions and release process

The workflow runs the unit suite, HTTP checks and 50-question regression on Linux and Windows. It then builds the container on Linux, checks the running service and shuts it down. A version tag matching v* also creates a downloadable Actions artifact from tracked files. There is no cloud deployment or external registry push.

To publish later, review NOTICE.md, choose the terms for your code and review the saved outputs. From the extracted project folder, create an empty repository in your own GitHub account first. Use the actual repository URL in place of the placeholder.

~~~powershell
git init -b main
git add .
git status --short
git commit -m "Package RetailMind analytics and local inference workflows"
git remote add origin YOUR_REPOSITORY_URL
git push -u origin main
~~~

After the checks pass, create a version tag if desired. Keep the generated retail.db, environment files, personal chats and monitor.sqlite out of version control. The compressed data file is intentionally tracked.

## Reproduction

Run `python -m unittest discover -v` with OLLAMA_MODEL unset. Run `python benchmark.py` to replace the offline benchmark CSV under evidence/. The paired model comparison is separate. Running evaluate.py replaces its corresponding eval_*.json. For optional raw-data reconstruction install data-requirements.txt and run prepare.py. This replaces retail.db. Back up changes first. Use training-requirements.txt only for retraining as described in FEATURES.md.
