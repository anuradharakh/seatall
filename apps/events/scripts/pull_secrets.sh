#!/usr/bin/env bash
# OPTIONAL: the service reads Secret Manager by itself (app/secrets.py). This writes a local apps/events/.env copy
# from Google Secret Manager without printing any value, for offline work.
# Needs: `gcloud auth login` and a project (gcloud config set project YOUR_PROJECT_ID), and access to the secrets.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 177                                   # the file is readable by you only
tmp="$(mktemp .env.XXXXXX)"
trap 'rm -f "$tmp"' EXIT
{
  echo "XAI_MODEL=${XAI_MODEL:-grok-4.7}"
  for name in XAI_API_KEY SEATGEEK_CLIENT_ID; do
    value="$(gcloud secrets versions access latest --secret="$name")"
    printf '%s=%s\n' "$name" "$value"
  done
} > "$tmp"
mv "$tmp" .env
trap - EXIT
echo "Wrote apps/events/.env ($(wc -l < .env | tr -d ' ') lines, values not shown). It is git-ignored."
