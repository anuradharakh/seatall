# The SeatAll API and agent, with the web app inside it: the API serves the web build (app/web_static.py), so the web app and
# the API share one address and the sign-in cookie works. Build from the REPO ROOT (the image needs apps/api and apps/mobile):
#   docker build --platform linux/amd64 -f apps/api/Dockerfile -t seatall-api .
# Cloud Run gives the port in $PORT. Needs the settings and secrets listed in docs/DEPLOYMENT_PLAN.md section 4 (nothing is baked in).

# Stage 1: the web app as static files. An empty API address means "the address that served the page".
FROM node:22-slim AS web
WORKDIR /web
COPY apps/mobile/package.json apps/mobile/package-lock.json ./
RUN npm ci
COPY apps/mobile/ .
ENV EXPO_PUBLIC_API_BASE_URL="" CI=1
RUN npx expo export --platform web --output-dir dist

# Stage 2: the API, with the web build in /app/web
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY apps/api/requirements.txt .
RUN pip install -r requirements.txt

COPY apps/api/ .
COPY --from=web /web/dist ./web
RUN useradd --system --create-home app && chown -R app /app
USER app

# One worker: the agent's background work and the live-chat listener live in this process (CPU always allocated on Cloud Run).
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}"]
