# The events service: one image, three jobs. Build:  docker build -t seatall-events apps/events
#   ingest job:     args  app.ingest --source seatgeek        (also: choose_chicago, grok, luma)
#   compile / embed args  app.compile    |    app.embed
#   Muse webhook:   args  uvicorn webhook.main:app --host 0.0.0.0 --port 8080
#   migrations:     args  alembic upgrade head   (after scripts.setup_database with the admin URL)
# The entrypoint is `python -m`, so the first argument is a module. Settings and secrets come from the environment (nothing baked in).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 EVENTS_ENV=prod
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd --system --create-home app && chown -R app /app
USER app

ENTRYPOINT ["python", "-m"]
CMD ["app.compile"]
