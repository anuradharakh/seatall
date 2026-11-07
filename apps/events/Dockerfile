# The events service image: the Muse webhook on Cloud Run (docs/events/MUSE_HOSTING_PLAN.md), and later the
# events-ingest job. No keys inside: they come from the environment or Secret Manager (app/secrets.py).
#   docker build -t seatall-events apps/events
#   docker run --rm -p 8098:8080 -e MUSE_WEBHOOK_TOKEN=... -e EVENTS_DATABASE_URL=...@host.docker.internal:5432/seatall seatall-events
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8080

WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini .
COPY app ./app
COPY webhook ./webhook
COPY migrations ./migrations
COPY scripts ./scripts

RUN useradd --create-home --uid 10001 events
USER events

# Cloud Run sets PORT. No access log: Muse's URL carries the token, and Cloud Run already logs each request once.
CMD ["sh", "-c", "exec uvicorn webhook.main:app --host 0.0.0.0 --port ${PORT} --no-access-log"]
