#!/usr/bin/env bash
# Deploy one Cloud Run service so the new version only gets traffic after it has answered (sourced by .github/workflows/deploy.yml).
# Needs REGION and DEPLOYER (the deployer service account) in the environment and gcloud signed in as the deployer.
set -euo pipefail

deploy_gated() {  # service, image
  local svc=$1 image=$2 url cand token

  # The service keeps its settings, secrets and service account; only the image changes. No traffic, but a test address (tag "candidate").
  # A revision that cannot start (for example the API's production settings check) makes this command fail, so traffic never moves.
  gcloud run deploy "$svc" --region "$REGION" --image "$image" --no-traffic --tag candidate --quiet

  url=$(gcloud run services describe "$svc" --region "$REGION" --format='value(status.url)')
  cand="${url/https:\/\//https://candidate---}"
  # The services are private: the call needs a Google ID token for the service's address. The deployer may invoke them (runbook Phase 4).
  token=$(gcloud auth print-identity-token --impersonate-service-account="$DEPLOYER" --audiences="$url" --include-email)
  [ -z "${GITHUB_ACTIONS:-}" ] || echo "::add-mask::$token"      # hides it in GitHub's log; run by hand, the token is never printed

  curl --fail --silent --show-error --max-time 20 --retry 6 --retry-delay 5 --retry-all-errors \
       -H "Authorization: Bearer $token" "$cand/health/ready" >/dev/null
  echo "$svc: the new version answered /health/ready at its test address"

  gcloud run services update-traffic "$svc" --region "$REGION" --to-latest --quiet
  gcloud run services update-traffic "$svc" --region "$REGION" --remove-tags candidate --quiet
  echo "$svc: now serving $image"
}
