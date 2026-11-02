# The SeatAll API and agent. Build from this folder:  docker build -t seatall-api apps/api
# Cloud Run gives the port in $PORT. Needs the settings and secrets listed in docs/DEPLOYMENT_PLAN.md section 4 (nothing is baked in).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd --system --create-home app && chown -R app /app
USER app

# One worker: the agent's background work and the live-chat listener live in this process (CPU always allocated on Cloud Run).
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}"]
