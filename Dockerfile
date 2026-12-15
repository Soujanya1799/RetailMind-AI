FROM python:3.12-slim AS data
WORKDIR /build
COPY bootstrap.py ./
COPY data/retail.db.gz data/
RUN python bootstrap.py

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RETAIL_BIND=0.0.0.0 RETAIL_BROWSER=0 RETAIL_STATE_DIR=/state
WORKDIR /app
COPY requirements.txt report-requirements.txt api-requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt && python -m pip check && useradd -u 10001 -m retail && mkdir /state && chown retail /state
COPY --from=data --chown=retail /build/retail.db ./retail.db
COPY *.py snapshot.json eval_*.json ./
COPY web/ web/
COPY licenses/ licenses/
COPY NOTICE.md ./
USER retail
EXPOSE 8765
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=4 CMD ["python","-c","from urllib.request import urlopen; urlopen('http://127.0.0.1:8765/health',timeout=4)"]
CMD ["python","app.py"]
