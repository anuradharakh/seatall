# SeatAll Social Event Inbox (Muse → SeatAll, PACT provider POC)

> **Archived.** SeatAll uses [`apps/muse_webhook`](../../muse_webhook) for Muse.
> This POC is kept in case Muse adds PACT support. See
> [`apps/archive/README.md`](../README.md) for why it's parked and what would bring it back.

Standalone FastAPI service where **SeatAll is the PACT provider and Meta Muse
is the caller**. A user tells Muse "send SeatAll the events I've been looking
at"; Muse calls our A2A interface with those events written as plain text.
We authenticate Muse, pull the events out of the prose, store them for that
user, and reply with a signed PACT receipt.

This is the reverse of `apps/archive/muse_a2a`, where SeatAll pulls from Muse. That
direction has no basis in a published spec. This one follows PACT's
published direction. Nothing in `apps/archive/muse_a2a` or any other app is changed
or imported.

It runs on **port `8096`**. By default it is fully offline: Muse is
simulated with a locally generated ES256 key, and no Meta endpoint is ever
called. It is read-only toward the user: it receives and stores, nothing else.

## Quick start

```bash
cd apps/archive/muse_inbound
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

Play Muse, in-process (no server needed):

```bash
python muse_sim.py user_001                   # tidy, numbered list
python muse_sim.py user_002 --message messy   # run-on chat text, vague times
python muse_sim.py user_003 --text "DJ set at Smartbar sat 11pm https://www.threads.net/@smartbar/post/1"
python muse_sim.py user_001 --tamper expired  # or bad-signature, wrong-audience, non-text, unlinked-user
```

Muse's message and SeatAll's reply go to stderr. The full A2A reply JSON,
including the receipt, goes to stdout.

Or run the server and point the simulator at it:

```bash
uvicorn main:app --reload --port 8096
python muse_sim.py user_001 --message messy --server http://127.0.0.1:8096
```

Then look at `GET /v1/debug/users/user_001/events` and `GET /v1/debug/audit`,
or open <http://127.0.0.1:8096/docs>.

## Endpoints

| Method | Path                                   | Purpose                                              |
|--------|----------------------------------------|------------------------------------------------------|
| GET    | `/.well-known/agent-card.json`         | A2A Agent Card (PACT §2.1 fields, skill `share_events`) |
| GET    | `/.well-known/jwks.json`               | Public key that verifies our receipts                |
| POST   | `/a2a/message:send`                    | Muse shares events as text (PACT §4.1)               |
| GET    | `/a2a/tasks`                           | Empty `ListTasksResponse` (PACT §4)                  |
| GET    | `/a2a/tasks/{id}`, POST `…:cancel`     | `TASK_NOT_FOUND` (we create no tasks)                |
| GET    | `/v1/debug/state`, `/v1/debug/audit`, `/v1/debug/users/{id}/events` | Inspect the store |
| POST   | `/v1/debug/reset`                      | Clear events, replies, and audit log                 |

A2A errors use the PACT §6 shape:
`{"error": {"code", "status", "message", "details": [{"@type": "...ErrorInfo", "reason", "domain": "a2a-protocol.org"}]}}`.
Auth failures (401) and unlinked users (403) use the same shape without
`details`, since PACT doesn't define them as A2A errors. Debug routes use the
repo's usual `{"error": {"code", "message"}}`.

## What happens on `message:send`

1. **Authenticate** the personal-agent JWT (PACT §3.2), in `app/auth.py`:
   ES256/RS256 only, `iss` is a registered and enabled agent, signature
   checked against that agent's JWKS by `kid` (refetched once on an unknown
   `kid`), `aud` is our assigned audience as a single string, `exp` at most
   300 s after `iat`, `iat` no more than 30 s in the future, 30 s clock skew.
   Failure: 401.
2. **Map the user**: the pair (`iss`, `sub`) must be linked to one of
   `user_001`–`user_004`. Failure: 403.
3. **Validate the message** (PACT §4.1), in `app/a2a.py`: `role` is
   `ROLE_USER`, `messageId` is present, `taskId` is absent (else 404
   `TASK_NOT_FOUND`), and every part is text (else 400
   `CONTENT_TYPE_NOT_SUPPORTED`). There must be at least one non-blank text
   part, the text is capped at 20,000 characters, and any `contextId` must
   be one we issued. `metadata` and `configuration` are ignored.
4. **Replay check**: the same `messageId` from the same user gets the
   original reply back, and nothing is stored twice.
5. **Extract** events from the text (see below).
6. **Store and reply**: in one write, save the new events (an event already
   saved with the same title and date is skipped as a duplicate), the reply,
   and the audit entry. Then return a `ROLE_AGENT` message listing what was
   saved, with our signed receipt in `metadata["pact.receipt"]`.

Every call is audited, accepted or rejected, with the original text when it
got far enough to be parsed.

## Event extraction

Extractors implement `EventExtractor.extract(text, today=...)` and return
Pydantic-validated `ExtractedEvent`s, with these fields: `title`,
`category` (tech/ai/music/other), `start_date`, `starts_at` (only when a time
was given), `venue`, `city`, `source_platform`, and `source_url` (http(s)
only).

- **`heuristic`** (default; used by the tests) is regex-based and
  deterministic. It handles numbered lists, run-on chat text, "thurs 6:30pm",
  "Oct 25", "tomorrow", links on their own line, and `@ Venue`. It does not
  treat "9ish" as a time, and it will miss phrasings it has no pattern for.
- **`gemini`** uses Gemini on Vertex AI, with the same client setup and env
  vars as `apps/api/app/services/gemini_service.py` (`GCP_PROJECT_ID`,
  `GCP_LOCATION`, `GEMINI_MODEL`). The output is constrained to a JSON schema
  and validated per event; invalid events are dropped. The message is treated
  as untrusted data in the prompt. To enable it:
  ```bash
  pip install -r requirements-llm.txt
  gcloud auth application-default login
  EVENT_EXTRACTOR=gemini uvicorn main:app --port 8096
  ```
  The tests exercise it with a fake client. It has **not** been run against
  real Vertex AI in this POC.

## Is a delegation grant needed? No, and here's why

PACT's delegation flow (§5) exists so a personal agent can act on the user's
account at the business: read their orders, cancel things. The business
issues a scoped, short-lived token after the user approves at the business.
In this flow, Muse doesn't touch anything the user has at SeatAll. It hands
over information the user chose to share, at the user's request, and we only
store it. The personal-agent JWT already tells us which agent is calling and
which user it speaks for, and the user's instruction to Muse is the consent
to share. A grant would add a consent screen and token plumbing without
protecting anything. So the Agent Card requires only `paJwt`, and receipts
carry `"grantId": null` and `"scopesUsed": []`.

One gap remains, and production must fill it: **account linking**. A valid
PA JWT proves "Muse user `mu_7f3a…`", not "SeatAll user `user_001`". Here
that link is a fixed table in `app/config.py`. In production it needs a
one-time linking step: PACT's device-authorization flow would do it, or a
"connect Muse" button in our app. After that, pushes need only the PA JWT. If
we later let Muse **read** from SeatAll (for example "what's in my inbox?"),
that is acting on the account, and a delegation grant with a
`social_events:read` scope becomes necessary.

## Configuration

| Variable                       | Default                  | Purpose                                     |
|--------------------------------|--------------------------|---------------------------------------------|
| `EVENT_EXTRACTOR`              | `heuristic`              | `heuristic` or `gemini`                     |
| `MUSE_INBOUND_PUBLIC_BASE_URL` | `http://127.0.0.1:8096`  | Base URL; `{base}/a2a` is the interface URL and the assigned JWT audience |
| `MUSE_INBOUND_STORE_PATH`      | `data/store.json`        | JSON state file                              |
| `MUSE_INBOUND_KEYS_DIR`        | `data/keys`              | Dev keys: mock Muse key + JWKS, our receipt key |
| `MUSE_INBOUND_TIMEZONE`        | `America/Chicago`        | Resolves "fri", "7pm", and similar           |
| `MUSE_INBOUND_DEBUG_ROUTES`    | `true`                   | `false` removes `/v1/debug/*`                |

`data/` is gitignored. It holds received events, the audit log (including
original message text), and private dev keys. The server and `muse_sim.py`
must share the same `data/keys` folder.

## Spec alignment: published vs. assumed

Checked 2026-10-10.

**Follows the published PACT spec** ([openpactprotocol.org/spec](https://openpactprotocol.org/spec)):
the Agent Card's required fields and the `paJwt` scheme (§2.1); the PA JWT
rules (§3.2: ES256/RS256 only, issuer/audience/`sub`, the 300 s lifetime cap,
30 s skew, verification via JWKS, user = (agent, `sub`)); `message:send`
validation (§4.1); the reply shape (§4.2); the task stubs; the error shapes
and reasons (§6); and the receipt claim names in `metadata["pact.receipt"]`
as `{jws, claims}` (§5.6).

**Our assumptions or choices:**
- No delegation grant (reasoning above), so `grantId: null` and
  `scopesUsed: []`. PACT only describes receipts for calls made under
  delegation; we still sign one as an audit record.
- The receipt key is served at `/.well-known/jwks.json`. PACT puts it at the
  `jwks_uri` of the provider's RFC 8414 metadata, and we have no
  authorization server.
- `actions: [{"tool": "save_shared_events", "argsHash": "sha256:…"}]`, where
  the hash is over the message text. PACT doesn't specify the hash.
- 403 `PERMISSION_DENIED` for a valid agent whose user isn't linked to us.
- The static (issuer, `sub`) → user table, and a `file:` URI as the mock
  agent's `jwks_uri`.
- Events arrive as prose in text parts, because PACT providers should expect
  text-only parts. That is why extraction exists at all.

**Not confirmed about Muse.** Everything about Muse's behavior is assumed:
that it calls third-party A2A agents, that it speaks PACT, that it can read
the user's Instagram/Threads activity, and that it would share it. See the
research notes in the summary that accompanied this POC.

## Tests

```bash
pytest
```

The 34 tests cover the Agent Card; acceptance plus receipt verification
against our JWKS; rejections for a bad signature, wrong audience, expired
token, lifetime over 300 s, `iat` in the future, HS256, malformed and missing
tokens; an unknown user; non-text parts and the other §4.1 violations;
replay; duplicates; `contextId` reuse; task stubs; both sample messages
through the regex extractor; the Gemini extractor with a fake client; and the
simulator, including every `--tamper` mode.

## Files

```text
apps/archive/muse_inbound/
├── main.py                  FastAPI app: Agent Card, JWKS, message:send, tasks, debug
├── muse_sim.py              CLI that plays Muse (signs a PA JWT, sends text)
├── app/
│   ├── config.py            settings, test users, (issuer, sub) links, agent registration
│   ├── agent_card.py        Step 1: A2A Agent Card
│   ├── auth.py              Step 2: personal-agent JWT verification (§3.2)
│   ├── keys.py              ES256 dev keys, JWKS resolver (https or file: fetch)
│   ├── a2a.py               Step 3: message:send validation, reply shape
│   ├── extraction/          Step 4: interface, heuristic.py, gemini.py
│   ├── receipts.py          Step 5: PACT receipts signed by us
│   ├── inbox.py             the request pipeline + runtime wiring
│   ├── mock_muse.py         Step 6 helpers: mock Muse key, PA JWTs, sample messages
│   ├── store.py             Step 7: JSON store and audit log
│   └── errors.py            PACT §6 error shapes
└── tests/
```
