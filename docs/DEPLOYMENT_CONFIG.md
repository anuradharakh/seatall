# Production configuration: what every service needs, and what is missing

Read this with [`DEPLOYMENT_PLAN.md`](./DEPLOYMENT_PLAN.md) section 4. It was made by reading the code (2026-11-14), not by running anything in GCP.
Secret **names** (Secret Manager) and **environment variable names** (what the code reads) are not always the same; the tables show both.

## 1. Settings per service

**Secret** = comes from Secret Manager. **Plain** = an ordinary environment variable on the Cloud Run service.

### API (`seatall-api`)

| Environment variable | Kind | Value in production | Notes |
|---|---|---|---|
| `DATABASE_URL` | Secret | role `seatall_app`, `postgresql+psycopg://…` | The API refuses to start without it |
| `EVENTS_READER_DATABASE_URL` | Secret | role `events_reader` | **Gap 5:** if missing, the API silently falls back to a local address |
| `BOOKING_PROVIDER_URL` | Plain | the booking service's URL | |
| `BOOKING_PROVIDER_KEY` | Secret | same value as the booking service's `BOOKING_API_KEY` | Secret name `BOOKING_API_KEY`, variable name differs. **Required** in production |
| `BOOKING_PROVIDER_AUTH` | Plain | `google` | The API also sends a Google ID token (audience: the booking service's address) so the booking service can stay private. Unset locally |
| `JEV_API` | Secret | the TypeSafe key | Secret name `JEV_API_KEY` in the plan; the code reads `JEV_API`. Without it every Jev use falls back to plain rules |
| `GOOGLE_PLACES_API_KEY` | Secret | | |
| `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` | Secret | the Calendar OAuth client | **Gap 3:** not in the plan's secret table |
| `GOOGLE_OAUTH_REDIRECT_URI` | Plain | `https://<api-url>/calendar/google/callback` | Must also be added to the OAuth client in the Google console |
| `SEATALL_OAUTH_STATE_SECRET` | Secret | a long random string | **Gap 3.** Required when `SEATALL_ENV=prod` (never generated there) |
| `SEATALL_KMS_KEY` | Plain | `projects/<id>/locations/<region>/keyRings/seatall/cryptoKeys/calendar-tokens` | Required when `SEATALL_ENV=prod` |
| `SEATALL_ENV` | Plain | `prod` | Refuses the local encryption key and a generated state secret |
| `GCP_PROJECT_ID`, `GCP_LOCATION` | Plain | project id, `us-central1` | Vertex AI (Gemini, embeddings) through the service account, no key |
| `GEMINI_MODEL` | Plain | `gemini-2.5-flash` | |
| `SEATALL_WEB_ORIGINS` | Plain | **unset** | The web app is served by the API itself, so the browser calls the same address and CORS is not needed. Only set it (comma separated) if the web app is ever hosted at another address |
| `SEATALL_ALLOW_USER_ID_PARAM` | Plain | **unset, never `true`** | The old `user_id` URL parameter: with it on, anyone could act as anyone. The tests set it; production must not |
| `SEATALL_WEB_DIR` | Plain | **unset** | Where the built web app is; the image puts it in `/app/web`, which is the default |
| `SEATALL_DEMO_TOOLS` | Plain | **unset or `false`** | The demo venue-cancel endpoint; the local `.env.example` sets it `true` |
| `LANGSMITH_TRACING` | Plain | `false` until Gap 9 is settled | |
| `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | Secret / Plain | | Only if tracing is on |
| `SEATALL_NWS_USER_AGENT` | Plain | an identifying agent string, never a person's email | |

The thresholds and switches (`SEATALL_GATE`, `SEATALL_YES_GATE`, `SEATALL_ROUTING`, …) have working defaults; leave them unset.

### Booking service (`seatall-booking`)

| Environment variable | Kind | Value | Notes |
|---|---|---|---|
| `BOOKING_ENV` | Plain | `prod` | Turns off debug and reset endpoints; refuses to start without the two below |
| `BOOKING_DATABASE_URL` | Secret | role `booking_app` | |
| `BOOKING_API_KEY` | Secret | a long random string | Every caller must send it as `X-Service-Key` |
| `BOOKING_DEMO_TOOLS` | Plain | unset | Off unless set when not local |
| `BOOKING_CORS_ORIGINS` | Plain | unset | Only the API calls it, server to server |

### Events (`seatall-events`: the ingest job and the Muse webhook)

| Environment variable | Kind | Value | Notes |
|---|---|---|---|
| `EVENTS_ENV` | Plain | `prod` (already set in the image) | Refuses to start without its database URL |
| `EVENTS_DATABASE_URL` | Secret | role `events_app` | |
| `XAI_API_KEY`, `SEATGEEK_CLIENT_ID` | Secret | | Grok costs money per call: keep `GROK_SPEND_CAP_USD` at its default |
| `LUMA_OAUTH` and `LUMA_TOKEN_STORE=gcp`, `LUMA_TOKEN_SECRET` | Secret / Plain | | The Luma sign-in is renewed and written back to Secret Manager |
| `GCP_PROJECT_ID`, `GCP_LOCATION` | Plain | | Embeddings through Vertex AI |
| `EVENTS_SCOPE`, `EVENTS_RADIUS_MILES`, `EVENTS_MIN_DAYS_AHEAD` | Plain | defaults (`friends`, 30, 1) | |

### Web app

No separate service and no settings. The web files are inside the API image: the Dockerfile builds them with `EXPO_PUBLIC_API_BASE_URL` empty, which means "the address that served the page", so the image does not depend on the API's address and nothing needs rebuilding when it changes.

## 2. Gaps found (to fix before or during deployment)

1. ~~The booking service could not be private~~ **Fixed.** With `BOOKING_PROVIDER_AUTH=google` the API sends a Google ID token (`booking_provider.py`; tested with the token source faked) next to its service key. Let the API's service account invoke the booking service (runbook 3.2). **Not yet proven on Cloud Run**: the first real check is the Phase 3 `curl` through the proxy, then one booking from the API.
2. ~~The nudges had no home~~ **Now a Cloud Run job** on the API image plus a Scheduler trigger every 5 minutes (runbook 3.5). One pass per run; overlapping runs are safe (each nudge is claimed by a unique key).
3. ~~Secrets missing from the plan~~ **Added** to the plan's table and to Phase 1 section 5 (`SEATALL_OAUTH_STATE_SECRET` is generated straight into Secret Manager; the Google OAuth client id and secret stay empty until Calendar is turned on). The API now refuses to start in production without the required ones (`app/startup_checks.py`) and names what is missing.
4. **Names that differ:** secret `JEV_API_KEY` is read as `JEV_API`; secret `BOOKING_API_KEY` is read as `BOOKING_PROVIDER_KEY` by the API and as `BOOKING_API_KEY` by the booking service. Map them when you attach secrets to the service.
5. ~~A missing events reader URL was silent~~ **Fixed:** `EVENTS_READER_DATABASE_URL` is one of the settings checked at start-up in production.
6. ~~CORS allowed every origin~~ **Fixed (S12b).** CORS now lists named origins only (`SEATALL_WEB_ORIGINS`), and with the web app served by the API itself the list stays empty in production.
7. ~~The demo switch must be off~~ **Enforced:** with `SEATALL_ENV=prod` the API refuses to start if `SEATALL_DEMO_TOOLS` or `SEATALL_ALLOW_USER_ID_PARAM` is on (the local example still has the demo switch `true`).
8. **Database connections.** The API holds several pools (`DB_POOL_SIZE`, `SEATALL_CHECKPOINT_POOL_SIZE`, `SEATALL_STORE_POOL_SIZE`), the booking service and events job hold their own, and every extra Cloud Run instance multiplies them. Keep the API at one to two instances at first, and compare the total with the instance's `max_connections`.
9. **Traces and privacy.** LangSmith receives the full prompts and tool results. Until private details are redacted before they leave, leave tracing off in production.
10. ~~Login~~ **Done (S12a–d).** Create the five accounts with `scripts.create_accounts` (runbook 2.6). Making `seatall-api` public is still a separate, deliberate step.
