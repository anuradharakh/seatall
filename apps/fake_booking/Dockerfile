# The booking service (a demo provider with its own schema). Build:  docker build -t seatall-booking apps/fake_booking
# Private on Cloud Run: only the API's service account may call it. Needs its database URL and BOOKING_API_KEY (Secret Manager).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd --system --create-home app && chown -R app /app
USER app

CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8090}"]
