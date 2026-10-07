# SeatAll Standalone MCP — Seeded Login Demo

This folder is independent from the existing SeatAll API and mobile applications. It copies the
**same demo user IDs, profile values, group IDs, group names, and memberships** from
`apps/api/app/data/mock_users.py`, then stores them in its own SQLite database.

## Seeded users

All four members use the password configured by `SEATALL_DEMO_PASSWORD`.
The default local password is:

```text
SeatAll@123
```

| User ID | Name | Default demo email |
|---|---|---|
| `user_001` | Alberto | `alberto@seatall.demo` |
| `user_002` | Beste | `beste@seatall.demo` |
| `user_003` | Minhae | `minhae@seatall.demo` |
| `user_004` | Anu | `anu@seatall.demo` |

The emails are environment settings. Later, replace them with actual verified user emails without
changing the stable IDs or group memberships.

## Seeded groups copied from the API

```text
SeatAll Team (seatall_team)
├── user_001 Alberto
├── user_002 Beste
├── user_003 Minhae
└── user_004 Anu

Dinner Duo (dinner_duo)
├── user_001 Alberto
└── user_002 Beste

Veg Friends (veg_friends)
├── user_001 Alberto
├── user_003 Minhae
└── user_004 Anu
```

User preferences and the current mock calendar flags/busy slots are also copied from the API.

## Login flow

```text
Connect SeatAll in ChatGPT
        ↓
SeatAll login page opens
        ↓
Choose user_001, user_002, user_003, or user_004
        ↓
Enter the shared demo password
        ↓
SeatAll issues an access token for that exact stable user ID
        ↓
ChatGPT calls who_am_i, list_my_groups, create_group_plan, and other tools
```

The demo authorization server implements dynamic client registration, OAuth authorization code,
PKCE `S256`, protected-resource metadata, and opaque bearer tokens. It is suitable for the
capstone POC, not production identity management.

## Run

```bash
cd mcp
python3 -m venv .venv
source .venv/bin/activate             # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env
seatall-mcp
```

Endpoints:

```text
MCP:                  http://localhost:8001/mcp
Health:               http://localhost:8001/health
OAuth metadata:       http://localhost:8001/.well-known/oauth-authorization-server
Protected metadata:   http://localhost:8001/.well-known/oauth-protected-resource/mcp
Protected fallback:   http://localhost:8001/.well-known/oauth-protected-resource
DCR endpoint:         http://localhost:8001/oauth/register
```

For ChatGPT, expose the service through a public HTTPS URL and set `MCP_PUBLIC_URL` to the exact
public MCP endpoint, for example:

```dotenv
MCP_PUBLIC_URL=https://your-seatall-tunnel.example/mcp
```

The `resource` value must exactly match the MCP URL used when configuring the connector.


## ChatGPT DCR validation

Before creating the ChatGPT plugin, confirm that the public tunnel exposes all three documents:

```bash
BASE_URL=https://your-ngrok-domain.ngrok-free.app

curl -sS "$BASE_URL/.well-known/oauth-protected-resource/mcp" | python3 -m json.tool
curl -sS "$BASE_URL/.well-known/oauth-authorization-server" | python3 -m json.tool

curl -i -sS -X POST "$BASE_URL/oauth/register" \
  -H 'Content-Type: application/json' \
  -d '{
    "client_name": "SeatAll DCR Check",
    "redirect_uris": ["https://chatgpt.com/connector/oauth/test-callback"],
    "grant_types": ["authorization_code"],
    "response_types": ["code"],
    "token_endpoint_auth_method": "none",
    "scope": "seatall:read seatall:write"
  }'
```

The registration call must return HTTP `201`, `Content-Type: application/json`, a generated
`client_id`, the registered `redirect_uris`, `grant_types`, `response_types`,
`token_endpoint_auth_method`, and the other accepted client metadata.

If ChatGPT reports that RFC 7591 is unsupported, verify that `MCP_PUBLIC_URL` uses the current
ngrok address, restart `seatall-mcp`, and delete/recreate the failed plugin connection.

## Demo chat

Log in as Anu (`user_004`) and ask:

```text
Who am I in SeatAll and which groups do I belong to?
```

Then:

```text
Create a restaurant plan for Veg Friends this Saturday in Chicago with a budget of $50 per person.
```

The plan organizer will automatically be `user_004`; the model does not supply a user ID.

## Calendar integration later

The current `calendar` profile values are copied from the API mock data. For real free/busy lookup:

1. Replace the demo emails in `.env` with actual verified emails.
2. Add a `calendar_connections` table with provider-specific OAuth tokens.
3. Require each member to connect Google Calendar or Microsoft Outlook.
4. Keep `user_001`–`user_004` unchanged and associate calendar connections by `user_id`.

Knowing an email is not sufficient to read a calendar; every user must authorize the calendar
provider separately.

## Tests

```bash
pytest -q
```

The tests verify the copied IDs/groups, shared-password authentication, OAuth PKCE exchange, group
visibility, plan membership authorization, availability, voting, and finalization.
