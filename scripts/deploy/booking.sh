#!/usr/bin/env bash
# Deploy the booking service. Use after a change in apps/fake_booking.
#   scripts/deploy/booking.sh [--dry-run] [--no-build]
source "$(dirname "$0")/common.sh"
parse_args "$@"
preflight
build_push booking apps/fake_booking/Dockerfile "$ROOT/apps/fake_booking"
roll seatall-booking "$REPO/booking:$TAG"
