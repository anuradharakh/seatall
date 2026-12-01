#!/usr/bin/env bash
# Deploy the API (it serves the web app too). Use after a change in apps/api or apps/mobile.
# The API image is built from the repo root (it needs apps/api and apps/mobile) and takes a while.
#   scripts/deploy/api.sh [--dry-run] [--no-build]
# If the change adds a database migration, run it first (docs/DEPLOYMENT_RUNBOOK_PHASES_2_3.md 2.4); the old version keeps serving until the new one answers.
source "$(dirname "$0")/common.sh"
parse_args "$@"
preflight
build_push api apps/api/Dockerfile "$ROOT"
roll seatall-api "$REPO/api:$TAG"
update_jobs "$REPO/api:$TAG" seatall-triggers      # the nudges job runs the same image
