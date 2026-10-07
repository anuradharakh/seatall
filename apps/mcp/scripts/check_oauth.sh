#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${1:-}"
if [[ -z "$BASE_URL" ]]; then
  echo "Usage: $0 https://your-ngrok-domain.ngrok-free.app" >&2
  exit 2
fi
BASE_URL="${BASE_URL%/}"

echo "== Protected resource metadata =="
curl -fsS "$BASE_URL/.well-known/oauth-protected-resource/mcp" | python3 -m json.tool

echo
echo "== Authorization server metadata =="
curl -fsS "$BASE_URL/.well-known/oauth-authorization-server" | python3 -m json.tool

echo
echo "== RFC 7591 registration response =="
curl -fsS -D - -X POST "$BASE_URL/oauth/register" \
  -H 'Content-Type: application/json' \
  -d '{
    "client_name": "SeatAll DCR Check",
    "client_uri": "https://chatgpt.com",
    "redirect_uris": ["https://chatgpt.com/connector/oauth/test-callback"],
    "grant_types": ["authorization_code"],
    "response_types": ["code"],
    "token_endpoint_auth_method": "none",
    "scope": "seatall:read seatall:write"
  }'
echo
