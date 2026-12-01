# Deploying SeatAll on GCP: Phase 4 (the deploy workflow) runbook

Continues [`DEPLOYMENT_RUNBOOK_PHASES_2_3.md`](./DEPLOYMENT_RUNBOOK_PHASES_2_3.md). **Do this only after Phase 3 worked by hand**: the services are deployed, you signed in through the tunnel,
TEST_001 passed, and you know how to roll back (3.6). The workflow only changes what a manual deploy already set up.
**Nothing here has been run, and the workflow has not run once** (it can only run on GitHub, on `master`). Written to be public: placeholders only (`<OWNER>/<REPO>`, `<PROJECT_ID>`);
the real values go into repository *variables*, never into a file. The `gcloud` flags are written from memory: when one is rejected, check it against Google's current reference.

## 4.0 What it does

[`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml) is started by hand (Actions, Deploy, Run workflow), only from `master`, and does nothing until the variable `DEPLOY_ENABLED` is `true`.
In order:

1. Refuses to run unless CI passed for this exact commit.
2. Signs in to Google with Workload Identity Federation (no key file anywhere) as the `seatall-deployer` account.
3. Builds the API image (it contains the web app), the booking image and the events image, tags them with the commit's short hash and pushes them.
4. Runs the migrations as three Cloud Run jobs, each as its own service's database role (never an admin).
5. Deploys booking, then the API, each **with no traffic** and a test address (`candidate`), checks `/health/ready` there with a Google ID token, and only then moves traffic.
   A version that cannot start (including the API's own production settings check) or fails the check never serves anyone; the old one keeps going.
6. Updates the images of the nudges job and the events jobs. It never touches the Muse webhook (see 4.7).

It does **not** create services, secrets, databases or accounts, change a service's settings, or make anything public. Those stay manual.

## 4.1 What the deployer may do

> **Already granted by the project owners (2026-11-16):** Cloud Run Admin and Artifact Registry Writer to the deployer (project level), Service Account User on the four runtime accounts,
> and Secret Accessor to the runtime accounts. That covers most of this section (Cloud Run Admin also includes setting who may call a service). Still to ask for: Cloud Scheduler Admin, and the
> OpenID token creator role on itself (the workflow's test call). The commands below are the narrower, least-privilege version: skip what is already there.

`seatall-deployer` exists from Phase 1 with no roles. Give it only what the workflow needs. It gets **no** access to secrets, to the database, or to Cloud SQL.

```bash
export OWNER_REPO=<OWNER>/<REPO>
export SA_DEPLOYER="seatall-deployer@${PROJECT_ID}.iam.gserviceaccount.com"
bind() { gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$1" --role="$2" --condition=None >/dev/null; }

bind "$SA_DEPLOYER" roles/run.developer                         # deploy services, update and run jobs
gcloud artifacts repositories add-iam-policy-binding seatall --location "$REGION" \
  --member="serviceAccount:$SA_DEPLOYER" --role=roles/artifactregistry.writer     # push images

# deploying a service or job that runs as another account means "acting as" it: allow it for the three runtime accounts only
for sa in "$SA_API" "$SA_BOOKING" "$SA_EVENTS"; do
  gcloud iam service-accounts add-iam-policy-binding "$sa" --member="serviceAccount:$SA_DEPLOYER" --role=roles/iam.serviceAccountUser
done

# the workflow tests a new version at its private test address: it must be allowed to call the two private services,
# and to make a Google ID token as itself
for s in seatall-api seatall-booking; do
  gcloud run services add-iam-policy-binding "$s" --region "$REGION" --member="serviceAccount:$SA_DEPLOYER" --role=roles/run.invoker
done
gcloud iam service-accounts add-iam-policy-binding "$SA_DEPLOYER" \
  --member="serviceAccount:$SA_DEPLOYER" --role=roles/iam.serviceAccountOpenIdTokenCreator
```

Check: `gcloud projects get-iam-policy "$PROJECT_ID" --flatten=bindings --filter="bindings.members:seatall-deployer" --format="table(bindings.role)"` lists `run.developer` only (the others are on the
repository, accounts and services).

## 4.2 Let GitHub in without a key (Workload Identity Federation)

GitHub proves who it is with a short-lived token; Google trusts it only for **this repository and the `master` branch**, and only for the deployer account.

```bash
gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions"

gcloud iam workload-identity-pools providers create-oidc github-actions --location=global --workload-identity-pool=github \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
  --attribute-condition="assertion.repository=='${OWNER_REPO}' && assertion.ref=='refs/heads/master'"

export POOL=$(gcloud iam workload-identity-pools describe github --location=global --format="value(name)")
gcloud iam service-accounts add-iam-policy-binding "$SA_DEPLOYER" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/${POOL}/attribute.repository/${OWNER_REPO}"

export WIF_PROVIDER=$(gcloud iam workload-identity-pools providers describe github-actions \
  --location=global --workload-identity-pool=github --format="value(name)")
echo "$WIF_PROVIDER"          # projects/<number>/locations/global/workloadIdentityPools/github/providers/github-actions
```

The attribute condition is the lock: a fork, another repository or another branch is refused by Google, whatever the workflow file says.

## 4.3 The migration jobs (once)

Same images as Phase 3 (`$REPO`, `$TAG` and `$CONN` from there). Each runs as its own service account and database role, so a migration can never use admin rights
(the roles and schemas were created once in Phase 2.4 by you).

```bash
export SA_API SA_BOOKING SA_EVENTS REPO TAG CONN

# SeatAll's own tables, then the agent's memory tables
gcloud run jobs create seatall-migrate --region "$REGION" --image "$REPO/api:$TAG" --service-account "$SA_API" \
  --set-cloudsql-instances "$CONN" --set-env-vars "GCP_PROJECT_ID=${PROJECT_ID},GCP_LOCATION=${REGION}" \
  --set-secrets "DATABASE_URL=DATABASE_URL:latest" --task-timeout 10m --max-retries 0 \
  --command=sh --args="-c,python -m alembic upgrade head && python -m scripts.setup_langgraph"

gcloud run jobs create booking-migrate --region "$REGION" --image "$REPO/booking:$TAG" --service-account "$SA_BOOKING" \
  --set-cloudsql-instances "$CONN" --set-env-vars BOOKING_ENV=prod \
  --set-secrets "BOOKING_DATABASE_URL=BOOKING_DATABASE_URL:latest" --task-timeout 10m --max-retries 0 \
  --command=python --args="-m,alembic,upgrade,head"

# the events image's entrypoint is already "python -m"
gcloud run jobs create events-migrate --region "$REGION" --image "$REPO/events:$TAG" --service-account "$SA_EVENTS" \
  --set-cloudsql-instances "$CONN" \
  --set-secrets "EVENTS_DATABASE_URL=EVENTS_DATABASE_URL:latest" --task-timeout 10m --max-retries 0 \
  --args="alembic,upgrade,head"

for job in seatall-migrate booking-migrate events-migrate; do
  gcloud run jobs add-iam-policy-binding "$job" --region "$REGION" --member="serviceAccount:$SA_DEPLOYER" --role=roles/run.invoker
done
```

Run each once by hand and read the log: with the database already migrated in Phase 2 they must finish with exit code 0 and change nothing (Alembic prints no "Running upgrade" lines).

```bash
for job in seatall-migrate booking-migrate events-migrate; do gcloud run jobs execute "$job" --region "$REGION" --wait; done
```

**Rule for every future migration:** the old version is still serving while the migration runs and until the new one passes its check. So a migration may add (a column, a table, an index),
and removing or renaming something waits for a later deploy, after no running version uses it.

## 4.4 Tell the repository (variables, not secrets)

These are names and addresses, visible to anyone who can read the repository; no value here lets anyone do anything without GitHub's signed token from `master`.

```bash
gh variable set GCP_PROJECT_ID  --repo "$OWNER_REPO" --body "$PROJECT_ID"
gh variable set GCP_REGION      --repo "$OWNER_REPO" --body "$REGION"
gh variable set GCP_DEPLOYER_SA --repo "$OWNER_REPO" --body "$SA_DEPLOYER"
gh variable set GCP_WIF_PROVIDER --repo "$OWNER_REPO" --body "$WIF_PROVIDER"
```

(`gh` must be signed in as an account that can administer the repository: `gh auth status`.) **Last**, and only when you want deploys to be possible:

```bash
gh variable set DEPLOY_ENABLED --repo "$OWNER_REPO" --body true
```

## 4.5 The first run

Actions, Deploy, Run workflow, branch `master`, leave the four boxes ticked. Watch it; it takes about 10 to 15 minutes. Then:

```bash
gcloud run revisions list --service seatall-api --region "$REGION" --limit 3     # the new revision is the one with traffic
gcloud run services describe seatall-api --region "$REGION" --format="value(status.traffic)"
```

Repeat the smoke test from 3.6 through the tunnel. The expected first-run snags, in order of likelihood: a permission missing from 4.1 (the error names it), a `gcloud` flag Google renamed, the
ID-token step (the account needs the OpenID token creator role on itself), CI not yet green for that commit (the first step says so).

## 4.6 Rolling back, and switching it off

- **A bad version that failed its check:** nothing to do; it never had traffic. Read its log: `gcloud run services logs read seatall-api --region "$REGION" --limit 50`.
- **A bad version that passed its check but is wrong:** `gcloud run services update-traffic seatall-api --region "$REGION" --to-revisions <PREVIOUS_REVISION>=100` (list them with `revisions list`).
  A migration is not undone by this; restore the backup only if the data matters less than the fix (3.6).
- **Stop deploys:** `gh variable set DEPLOY_ENABLED --repo "$OWNER_REPO" --body false` (or delete the variable).
- **Cut GitHub's access completely:** `gcloud iam workload-identity-pools providers delete github-actions --location=global --workload-identity-pool=github`.

## 4.7 Limits, said plainly

- **No approval click.** For a private repository on a free plan GitHub has no required reviewers, so the guard is: manual start, `master` only, `DEPLOY_ENABLED`, CI green for the commit, and Google's own check that the request comes from this repository and branch.
- **The web app is part of the API image**, so a web-only change redeploys the API.
- **The Muse webhook is not part of this workflow.** A webhook service and its service account already exist in the project from the Muse work, so replacing it with this repository's image is a decision to make with whoever owns it (Phase 5), not something a deploy should do silently.
- **Settings and secrets are never touched.** A new setting the code needs is added by hand first (the API refuses to start without the required ones and says which).
- **Unverified until it has run:** the workflow was checked with `actionlint` only. Expect to fix a thing or two on the first run, as with CI.

## Undoing a step

| Step | Undo |
|---|---|
| 4.1 roles | `gcloud projects remove-iam-policy-binding` and the matching `remove-iam-policy-binding` on the repository, accounts and services |
| 4.2 federation | delete the provider, then the pool (`gcloud iam workload-identity-pools delete github --location=global`) |
| 4.3 jobs | `gcloud run jobs delete seatall-migrate booking-migrate events-migrate --region "$REGION"` (one name at a time) |
| 4.4 variables | `gh variable delete <NAME> --repo "$OWNER_REPO"` |
