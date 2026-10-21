# Social Event Indexer Agent (Meta Muse A2A POC)

> **Archived.** SeatAll uses [`apps/muse_webhook`](../../muse_webhook) for Muse.
> This POC is kept in case Muse adds PACT support. See
> [`apps/archive/README.md`](../README.md) for why it's parked and what would bring it back.

Standalone FastAPI service that acts as SeatAll's **business agent** in an
Agent-to-Agent (A2A) exchange with a user's **Meta Muse** personal agent. With
the user's PACT consent, it asks Muse for upcoming local tech, AI, and music
events found in the user's linked Instagram and Threads accounts, then stores
the result and Muse's signed receipt in a local audit trail.

It runs as a separate process on **port `8095`**. Nothing in `apps/api`,
`apps/fake_booking`, or `apps/mcp` imports it or is changed by it.

> **Everything here is mock or simulated.** Tokens are signed with local dev
> secrets, and by default Muse is simulated in-process, so no request leaves
> the machine. Scope is **read-only**: nothing is booked, posted, or RSVP'd.

## How the flow works

```text
 Meta consent (mock)          Muse agent                    This service
 ───────────────────          ──────────                    ────────────
                                  │  GET /.well-known/pap-manifest.json   (Step 1)
                                  │ ─────────────────────────────────────▶ name, scopes, endpoints
 user approves social_feed:read   │
 ─────── PACT grant (JWT) ──────▶ │  POST /v1/a2a/connect                 (Step 2)
                                  │ ─────────────────────────────────────▶ verify grant, save connection
                                  │
                                  │  POST {gateway}/a2a-gateway           (Step 3)
                                  │ ◀───────────────────────────────────── A2A message + Bearer request token
                                  │ ─────────────────────────────────────▶ events + pact.receipt (signed)
                                  │                                        verify receipt, write audit log
```

Step 4 is a debug route and a CLI script that trigger Step 3 on demand.

## Quick start

```bash
cd apps/archive/muse_a2a
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

### Option A: one command, no server

```bash
python trigger.py user_001
```

If `user_001` is not connected yet, the script pairs them with the Muse agent
`muse-user_001` using a mock grant. The grant goes through the same checks as
`POST /v1/a2a/connect`. The script then requests events and prints the result
as JSON. Use `--muse-agent-id <id>` to pair with a specific agent id.

### Option B: through the API

```bash
uvicorn main:app --reload --port 8095
```

Open <http://127.0.0.1:8095/docs>, then:

1. `POST /v1/debug/mock-grant` with `{"muse_agent_id": "muse-alberto"}`.
   Copy `pact_grant_token` from the response.
2. `POST /v1/a2a/connect` with:
   ```json
   {
     "user_id_in_platform": "user_001",
     "muse_agent_id": "muse-alberto",
     "pact_grant_token": "<token from step 1>"
   }
   ```
3. `POST /v1/debug/users/user_001/social-events`
4. `GET /v1/debug/audit?user_id=user_001` shows the connection and the
   transaction, including the signed receipt.

To see rejections, mint a grant with `"ttl_seconds": -120` (expired) or
`"issuer": "https://someone-else.example"` (untrusted issuer) and try to
connect with it.

## Test users

Only these four IDs are accepted. They match the first four personas in
`apps/api/app/data/mock_users.py`.

| user_id    | Name    | City for "local" events |
|------------|---------|-------------------------|
| `user_001` | Alberto | Chicago, IL             |
| `user_002` | Beste   | Chicago, IL             |
| `user_003` | Minhae  | Chicago, IL             |
| `user_004` | Anu     | Chicago, IL             |

## Endpoints

| Method | Path                                      | Purpose                                         |
|--------|-------------------------------------------|-------------------------------------------------|
| GET    | `/.well-known/pap-manifest.json`          | Step 1: public discovery manifest              |
| POST   | `/v1/a2a/connect`                         | Step 2: verify a PACT grant and pair a user    |
| POST   | `/v1/debug/users/{user_id}/social-events` | Step 4: run the Step 3 extraction for one user |
| POST   | `/v1/debug/mock-grant`                    | Mint a mock PACT grant for testing             |
| GET    | `/v1/debug/state`                         | Users, connections, and audit entry count      |
| GET    | `/v1/debug/audit`                         | Audit log, filterable by `user_id`             |
| POST   | `/v1/debug/reset`                         | Clear all connections and audit entries        |
| GET    | `/health`                                 | Liveness check                                 |

Errors use `{"error": {"code": "...", "message": "..."}}`, the same shape as
`apps/fake_booking`.

### What `/v1/a2a/connect` checks

| Check                                         | Failure                          |
|-----------------------------------------------|----------------------------------|
| User is one of the four test users            | 404 `unknown_user`               |
| `muse_agent_id` is URL-safe                   | 422                              |
| Signature verifies, token well-formed         | 401 `invalid_grant`              |
| `exp` not passed (30 s clock skew allowed)    | 401 `grant_expired`              |
| `iss` is the trusted Muse issuer              | 401 `untrusted_issuer`           |
| `aud` is this agent                           | 401 `invalid_audience`           |
| `sub` equals the `muse_agent_id` connecting   | 403 `grant_subject_mismatch`     |
| `scope` includes `social_feed:read`           | 403 `insufficient_scope`         |
| The Muse agent isn't linked to another user   | 409 `muse_agent_already_linked`  |

Every attempt for a known user is audited, including rejections.

### What the extraction checks

`request_social_events_from_muse()` (in `app/muse_client.py`) only keeps the
events if the receipt's signature verifies and the receipt names this grant,
this Muse agent, this agent, this `transactionId`, and a `resultHash` that
matches the events received. Otherwise the transaction is logged as `failed`,
with no event data, and the call raises `invalid_receipt`.

## Configuration

All settings have working defaults. Override them with environment variables:

| Variable                        | Default                                        | Purpose                                                 |
|---------------------------------|------------------------------------------------|---------------------------------------------------------|
| `MUSE_GATEWAY_MODE`             | `simulated`                                    | `simulated` answers in-process; `live` makes real HTTP calls |
| `MUSE_GATEWAY_URL_TEMPLATE`     | `https://meta.ai/{muse_agent_id}/a2a-gateway`  | Where `live` mode sends A2A requests                    |
| `MUSE_GATEWAY_TIMEOUT_SECONDS`  | `20`                                           | HTTP timeout for `live` mode                            |
| `PACT_MUSE_ISSUER`              | `https://mock-muse.invalid`                    | Trusted `iss` for grants; `pa` in receipts              |
| `PACT_JWKS_URL`                 | unset                                          | When set, verify grants and receipts via JWKS (ES256/RS256) |
| `PACT_MOCK_SIGNING_KEY`         | dev constant                                   | HS256 secret used by the mock Muse side                 |
| `MUSE_A2A_AGENT_SIGNING_KEY`    | dev constant                                   | HS256 secret for our outbound request tokens            |
| `MUSE_A2A_AGENT_ID`             | `seatall-social-event-indexer`                 | Our id: grant `aud`, request-token `iss`                |
| `MUSE_A2A_PUBLIC_BASE_URL`      | `http://127.0.0.1:8095`                        | Base URL advertised in the manifest                     |
| `MUSE_A2A_STORE_PATH`           | `data/store.json`                              | JSON state file                                         |
| `MUSE_A2A_DEBUG_ROUTES`         | `true`                                         | Set `false` to remove `/v1/debug/*`                     |

## What is stored

State is kept in `data/store.json`, which git ignores. It contains each user's
`muse_agent_id`, granted scopes, `grant_id`, and grant expiry, plus an
append-only audit log of connection attempts and A2A transactions. Each
transaction entry holds the request, the events, the signed receipt, and the
verified receipt claims. Raw grant tokens and request tokens are never written.

Each operation re-reads and atomically rewrites the file, so the server and
`trigger.py` can share it. This works for four users; it is not a database.

## Moving off the mocks

1. **Grant and receipt verification.** Set `PACT_JWKS_URL` to Meta's JWKS and
   `PACT_MUSE_ISSUER` to Meta's issuer. `JwksKeyResolver` in `app/pact.py`
   then verifies ES256/RS256 signatures by `kid`. `tests/test_pact.py` covers
   this path with a generated ES256 key.
2. **Outbound request tokens.** `mint_request_token` signs with HS256. Switch it
   to ES256/RS256 and publish our public key as a JWKS so Muse can verify us.
3. **Gateway.** Set `MUSE_GATEWAY_MODE=live` and point
   `MUSE_GATEWAY_URL_TEMPLATE` at the real endpoint.
4. **Grant lifetime.** PACT delegation tokens should live 1 hour or less and be
   refreshed. Mock grants last 7 days, and there is no refresh flow yet; the
   extraction refuses to run once the stored grant has expired.

## How this lines up with the published specs

Checked against public sources on 2026-10-09.

- **PACT** ([spec](https://openpactprotocol.org/spec)) is built on A2A and
  OAuth 2.0. The token claims (`scope` as a space-separated string,
  `grant_id`), the receipt claims (`grantId`, `user`, `pa`, `brand`,
  `scopesUsed`, `actions`, `ts`), the `pact.receipt` metadata key, the A2A
  `message` envelope (`messageId`, `role: ROLE_USER`, `parts`), the 30 s
  clock-skew limit, and the ES256/RS256 requirement all come from it.
- **Direction is reversed.** Published PACT has the personal agent call the
  business, and the business issues delegation tokens and signs receipts. This
  POC has the business ask Muse for data, which PACT does not define yet. The
  receipt fields `transactionId` and `resultHash`, and the `seatall.*`
  metadata keys, are our extensions.
- **PAP** (Personal Agent Protocol, announced by Meta and Sierra on
  2026-10-06) had not published its full spec at the time of writing. Early
  material puts discovery at `/.well-known/poppy.json` with OAuth server
  metadata (RFC 8414), not at `/.well-known/pap-manifest.json`. Revisit the
  manifest path and fields when PAP v0.1 is published.
- **Muse gateway URL.** The gateway URL here is an assumption. Meta has not
  published a Muse endpoint that businesses can call to pull data.

## Tests

```bash
pytest
```

Tests use a temporary store file and the in-process Muse simulator. No
network access is needed.

## Files

```text
apps/archive/muse_a2a/
├── main.py              FastAPI app: manifest, connect, debug/trigger routes
├── trigger.py           CLI for Step 4
├── app/
│   ├── config.py        settings, scopes, the four test users
│   ├── manifest.py      Step 1: PAP discovery manifest
│   ├── connections.py   Step 2: grant verification -> saved connection
│   ├── muse_client.py   Step 3: request_social_events_from_muse()
│   ├── pact.py          JWT verification/signing, receipts, key resolvers
│   ├── mock_muse.py     simulated Meta consent + Muse A2A gateway
│   ├── store.py         JSON-file store and audit log
│   ├── schemas.py       Pydantic models
│   └── errors.py        A2AError -> HTTP error response
└── tests/
```
