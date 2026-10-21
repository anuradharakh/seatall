# Archived apps

Code that works and has tests, but SeatAll doesn't use right now. Each app
here is standalone: nothing in `apps/api`, `apps/mobile`, or any other app
imports it. To bring one back, `git mv` it out of `archive/` and update the
paths in its README.

## Meta Muse integrations

SeatAll gets events from a user's Meta Muse agent through
[`apps/muse_webhook`](../muse_webhook): Muse POSTs to a per-user webhook URL.
That's the only route that works with Muse today; it has received real
deliveries.

The two POCs below use the PACT agent-to-agent protocol
([openpactprotocol.org](https://openpactprotocol.org)). They're parked
because Muse doesn't support PACT: it has no public PACT endpoint and can't
call external PACT agents. Both run only against a simulated Muse.

| App | Direction | Bring it back if |
|---|---|---|
| [`muse_a2a`](./muse_a2a) | SeatAll calls Muse and asks for the user's events (pull) | Muse publishes a PACT endpoint that business agents can call |
| [`muse_inbound`](./muse_inbound) | Muse calls SeatAll, which acts as a PACT provider, and sends events (push) | Muse can send messages to external PACT agents |

Compared with the webhook, both add signed, verifiable calls (PA-JWTs) and
signed receipts; the webhook relies on a secret per-user URL.
