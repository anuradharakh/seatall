#!/usr/bin/env bash
# Test the gate in deploy_gated.sh without Google: fake `gcloud` and `curl` record what the script does.
# The promise: traffic moves only after the new version answered; a version that cannot start or fails the check gets none.
# Run from the repository root:  bash .github/scripts/test_deploy_gated.sh
set -uo pipefail

repo=$(pwd)
bin=$(mktemp -d)          # left to the operating system's temp clean-up
export FAKE_LOG="$bin/log.txt"

cat > "$bin/gcloud" <<'FAKE'
#!/usr/bin/env bash
echo "gcloud $*" >> "$FAKE_LOG"
case "$*" in
  "run deploy"*) [ "${FAKE_DEPLOY_FAILS:-}" = 1 ] && { echo "revision failed to start" >&2; exit 1; } ;;
  "run services describe"*) echo "https://seatall-api-abc-uc.a.run.app" ;;
  "auth print-identity-token"*) echo "fake-id-token" ;;
esac
exit 0
FAKE
cat > "$bin/curl" <<'FAKE'
#!/usr/bin/env bash
echo "curl $*" >> "$FAKE_LOG"
[ "${FAKE_CHECK_FAILS:-}" = 1 ] && exit 22
exit 0
FAKE
chmod +x "$bin/gcloud" "$bin/curl"

failures=0
check() {  # label, then a command that succeeds when the promise holds
  local label=$1; shift
  if "$@"; then echo "ok   $label"; else echo "FAIL $label"; failures=$((failures + 1)); fi
}
run_case() {  # sets $code; the log is in $FAKE_LOG
  : > "$FAKE_LOG"
  ( env GITHUB_ACTIONS=true "$@" PATH="$bin:$PATH" REGION=us-central1 DEPLOYER=dep@x.iam \
      bash -c "cd '$repo' && source .github/scripts/deploy_gated.sh && deploy_gated seatall-api img:abc" ) > "$bin/out.txt" 2>&1
  code=$?
}

succeeded() { [ "$code" = 0 ]; }
failed() { [ "$code" != 0 ]; }
logged() { grep -q -- "$1" "$FAKE_LOG"; }
no_traffic_moved() { ! logged 'update-traffic'; }
traffic_moved_to_latest_and_tag_removed() { [ "$(grep -c 'update-traffic' "$FAKE_LOG")" = 2 ] && logged '--to-latest' && logged '--remove-tags candidate'; }
in_order() { awk '/run deploy/{d=NR} /curl /{c=NR} /--to-latest/{t=NR} END{exit !(d<c && c<t)}' "$FAKE_LOG"; }
token_only_masked() { grep -q '^::add-mask::fake-id-token$' "$bin/out.txt" && ! grep -v '^::add-mask::' "$bin/out.txt" | grep -q 'fake-id-token'; }
never_checked() { ! logged 'curl '; }
never_printed() { ! grep -q 'fake-id-token' "$bin/out.txt"; }

run_case X=1
check "a healthy version succeeds" succeeded
check "it is deployed with no traffic and a test tag first" logged 'run deploy .*--no-traffic --tag candidate'
check "the check goes to the test address, with a token" logged 'curl .*Authorization: Bearer fake-id-token https://candidate---seatall-api-abc-uc.a.run.app/health/ready'
check "then traffic moves to it and the test tag goes" traffic_moved_to_latest_and_tag_removed
check "the order is: deploy, check, move traffic" in_order
check "the token is registered as a secret and printed nowhere else" token_only_masked

run_case FAKE_CHECK_FAILS=1
check "a version that fails the check makes the run fail" failed
check "and gets no traffic" no_traffic_moved

run_case FAKE_DEPLOY_FAILS=1
check "a version that cannot start makes the run fail" failed
check "and gets no traffic" no_traffic_moved
check "and is never even checked" never_checked

# Run by hand (not inside GitHub Actions) the token must not be printed at all, not even for masking.
run_case GITHUB_ACTIONS=
check "run by hand, the token is never printed" never_printed
check "run by hand, it still checks, then moves traffic" in_order

if [ "$failures" = 0 ]; then echo "all deploy gate checks passed"; else echo "$failures check(s) failed"; exit 1; fi
