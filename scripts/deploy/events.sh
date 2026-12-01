#!/usr/bin/env bash
# Move the events jobs (SeatGeek, Choose Chicago, Luma, Grok, and the compile job if it exists) to a new events image. Use after a change in apps/events.
# The jobs are not services: nothing takes traffic. The next scheduled run (or a manual run) uses the new image.
#   scripts/deploy/events.sh [--dry-run] [--no-build]
source "$(dirname "$0")/common.sh"
parse_args "$@"
preflight
build_push events apps/events/Dockerfile "$ROOT/apps/events"
jobs=$(gcloud run jobs list --region "$REGION" --format='value(metadata.name)' | grep -E '^events-(ingest-|compile)' || true)
[ -n "$jobs" ] || { echo "no events jobs found in $PROJECT_ID" >&2; exit 1; }
# shellcheck disable=SC2086
update_jobs "$REPO/events:$TAG" $jobs
