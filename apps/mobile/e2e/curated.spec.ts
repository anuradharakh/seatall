// E2E-04: Home's curated events (C6). With the demo events (`make seed-events`), a card's "Let's go" opens the group's
// chat with "@SeatAll let's go to …" typed in and nothing sent; with none, the card says so instead of inventing one.
// One card (2026-11-03): when "SeatAll noticed" shows, it carries that group's events and one "Something else", and
// there's no second curated card asking you to plan.
import { expect, test } from "@playwright/test";

import { data } from "./seed";
import { signInAs, tid } from "./helpers";

test("a curated event's Let's go types it into the group chat, unsent", async ({ page }) => {
  const { people } = data();
  await signInAs(page, people.beste);
  const noticed = page.locator(tid("home-noticed"));
  const card = noticed.or(page.locator(tid("home-curated")));
  await expect(card.first()).toBeVisible({ timeout: 15000 });
  if (await noticed.isVisible()) {
    await expect(page.locator(tid("home-curated"))).toHaveCount(0);           // never two cards
    await expect(page.locator(tid("home-noticed-plan"))).toHaveCount(1);      // one way to plan something else
  }
  const events = card.first().locator('[data-testid^="curated-event-"]');
  await expect(events.first().or(card.first().getByText(/Nothing on the events list|isn't reachable|Want to float something/))).toBeVisible({ timeout: 15000 });
  if ((await events.count()) === 0) return;
  const title = (await events.first().innerText()).split("\n")[1];
  await events.first().click();
  await expect(page).toHaveURL(/\/chat\//);
  await expect(page.locator(tid("group-chat-input"))).toHaveValue(new RegExp(`^@SeatAll let's go to ${title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`));
});
