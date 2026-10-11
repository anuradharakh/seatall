# grok-docs: the Events Scout (two agents talking over A2A)

Everything about the Grok / A2A work lives here, on branch `grok-agent-integration`. Nothing here is on `master` yet.

| File | What it is |
|---|---|
| [`PLAN.md`](./PLAN.md) | The plan: research, options compared, the spike, the five-step build, risks, verification |
| [`STEPS.md`](./STEPS.md) | The working checklist: every step, its gate (done when), and its status. Updated with each commit |
| [`SPIKE.md`](./SPIKE.md) | Results of the spike (what worked, versions, latency, cost). Written as we learn |

Rules: same as the main project (plan before code, tests pass, review, then commit; never push or touch GCP without approval; no keys or real emails in git). The xAI key goes in `apps/api/.env` and the Scout's own `.env`, never in a file that is committed.
