FROM python:3.11-slim
WORKDIR /app
# libgomp: xgboost. curl: Herbie's byte-range HRRR downloads. The ecCodes library comes with the eccodes wheel.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir --retries 10 --timeout 60 -r requirements.txt && python -c "import eccodes, cfgrib, herbie; print('ecCodes', eccodes.codes_get_api_version())"
COPY rev3_model.py hrrr_features.py forecast_job.py store.py db.py main.py bootstrap_db.py apply_sql.py ./
COPY sql ./sql
COPY model ./model
COPY data/hex_static.parquet data/drought_fallback.parquet ./data/
ENV MODEL_DIR=/app/model MODEL_VARIANT=rev3 MIGRATIONS_DIR=/app/sql HRRR_SAVE_DIR=/tmp/hrrr PYTHONUNBUFFERED=1
# RUN_MODE=api serves the HTTP API, RUN_MODE=bootstrap prepares a new database (one-off), RUN_MODE=migrate runs
# SQL_FILE with DATABASE_ADMIN_URL (Postgres is not reachable from outside Azure), anything else runs the forecast job
# (PRODUCT=auto picks the 24h or 48h product from the UTC hour).
CMD ["sh", "-c", "if [ \"$RUN_MODE\" = api ]; then exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}; elif [ \"$RUN_MODE\" = bootstrap ]; then exec python bootstrap_db.py; elif [ \"$RUN_MODE\" = migrate ]; then exec python apply_sql.py \"$SQL_FILE\"; else exec python forecast_job.py; fi"]
