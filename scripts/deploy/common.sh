#!/usr/bin/env bash
# Shared by the per-service deploy scripts in this folder: source it, do not run it.
#
# Every script builds one image, pushes it, and puts it on the existing Cloud Run service or jobs. The service keeps its settings, secrets and
# service account; only the image changes. A service only gets traffic after the new version answers /health/ready at a test address
# (.github/scripts/deploy_gated.sh, the same code the Deploy workflow uses). Nothing here changes who may call a service, so a public API stays public.
#
# Needs: gcloud signed in as a person allowed to act as the deployer (Service Account Token Creator on it), Docker running, a clean checkout.
# Settings (environment): PROJECT_ID, REGION, DEPLOYER, TAG (default: the short commit id), ALLOW_NON_MASTER=1 to deploy from another branch for a test.
# Options of every script: --dry-run (print what would run, change nothing), --no-build (the image for TAG is already in the registry).
set -euo pipefail

: "${PROJECT_ID:=spring-2026-seatall}" "${REGION:=us-central1}"
ROOT=$(git rev-parse --show-toplevel)
export PROJECT_ID REGION
export DEPLOYER="${DEPLOYER:-seatall-deployer@${PROJECT_ID}.iam.gserviceaccount.com}"
export REPO="${REGION}-docker.pkg.dev/${PROJECT_ID}/seatall"
TAG="${TAG:-$(git -C "$ROOT" rev-parse --short HEAD)}"

# Every gcloud call below (and in deploy_gated.sh) goes to this project and acts as the deployer, whatever your default project is.
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"
export CLOUDSDK_AUTH_IMPERSONATE_SERVICE_ACCOUNT="$DEPLOYER"

DRY_RUN=0 BUILD=1
parse_args() {
  local a
  for a in "$@"; do
    case "$a" in
      --dry-run) DRY_RUN=1 ;;
      --no-build) BUILD=0 ;;
      *) echo "unknown option: $a (use --dry-run or --no-build)" >&2; exit 2 ;;
    esac
  done
}

run() {  # print the command; run it unless this is a dry run
  echo "+ $*"
  [ "$DRY_RUN" = 1 ] || "$@"
}

preflight() {
  command -v gcloud >/dev/null || { echo "gcloud is not installed" >&2; exit 1; }
  [ "$BUILD" = 0 ] || command -v docker >/dev/null || { echo "Docker is not installed" >&2; exit 1; }
  local branch; branch=$(git -C "$ROOT" branch --show-current)
  if [ "$branch" != master ] && [ "${ALLOW_NON_MASTER:-}" != 1 ]; then
    echo "You are on '$branch'. Deploy from master (the Deploy workflow does too), or set ALLOW_NON_MASTER=1 for a test." >&2; exit 1
  fi
  if [ -n "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ]; then
    echo "The checkout has uncommitted changes, so the image would not match a commit. Commit or stash them first." >&2
    [ "$DRY_RUN" = 1 ] || exit 1       # a dry run only warns, so it can be previewed before committing
  fi
  echo "project $PROJECT_ID, region $REGION, as $DEPLOYER, image tag $TAG, branch $branch$([ "$DRY_RUN" = 1 ] && echo ', DRY RUN')"
}

build_push() {  # name, Dockerfile (relative to the repo), build context
  local name=$1 dockerfile=$2 context=$3 image="$REPO/$1:$TAG"
  if [ "$BUILD" = 0 ]; then echo "(skipping the build: using $image)"; return; fi
  run gcloud auth configure-docker "${REGION}-docker.pkg.dev" --quiet
  run docker build --platform linux/amd64 -f "$ROOT/$dockerfile" -t "$image" "$context"
  run docker push "$image"
}

roll() {  # service, image: new version first, traffic only after it answers
  if [ "$DRY_RUN" = 1 ]; then echo "+ deploy_gated $1 $2   (no traffic, check /health/ready at the test address, then move traffic)"; return; fi
  # shellcheck source=/dev/null
  source "$ROOT/.github/scripts/deploy_gated.sh"
  deploy_gated "$1" "$2"
}

update_jobs() {  # image, then the jobs to move to it; a job that does not exist is skipped
  local image=$1 job; shift
  for job in "$@"; do
    if gcloud run jobs describe "$job" --region "$REGION" >/dev/null 2>&1; then
      run gcloud run jobs update "$job" --region "$REGION" --image "$image" --quiet
    else
      echo "(job $job does not exist, skipped)"
    fi
  done
}
