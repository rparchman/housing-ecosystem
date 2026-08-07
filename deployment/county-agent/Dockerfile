# Matches the established pattern from deployment/api/Dockerfile: python:3.11-slim,
# explicit COPY of only the directories this service actually needs (not the
# whole repo), a dedicated requirements.txt, gunicorn+uvicorn worker.
FROM python:3.11-slim

WORKDIR /app

# county_agent/db.py uses api.db's connection pool (api/db.py) rather than
# opening its own — reused, not duplicated — so api/ has to be present.
# pipeline/ is needed for pipeline.ingestion.* (parcel_normalizer,
# dedup, db_writer, shapefile_to_geojson) which county_agent wraps
# instead of reimplementing.
COPY county_agent /app/county_agent
COPY api /app/api
COPY pipeline /app/pipeline
COPY deployment/county-agent/gunicorn_conf.py /app/gunicorn_conf.py
COPY deployment/county-agent/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000

CMD ["gunicorn", "-c", "gunicorn_conf.py", "county_agent.main:app"]
