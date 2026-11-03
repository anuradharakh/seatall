// E2E-04: Home's curated events (C6). With the demo events (`make seed-events`), a card's "Let's go" opens the group's
// chat with "@SeatAll let's go to …" typed in and nothing sent; with none, the card says so instead of inventing one.
import { expect, test } from "@playwright/test";

import { data } from "./seed";
import { signInAs, tid } from "./helpers";

test("a curated event's Let's go types it into the group chat, unsent", async ({ page }) => {
  const { people } = data();
  await signInAs(page, people.beste);
  const card = page.locator(tid("home-curated"));
  await expect(card).toBeVisible({ timeout: 15000 });
  const events = card.locator('[data-testid^="curated-event-"]');
  if ((await events.count()) === 0) {
    await expect(card).toContainText(/Nothing on the events list|isn't reachable/);
    return;
  }
  const title = (await events.first().innerText()).split("\n")[1];
  await events.first().click();
  await expect(page).toHaveURL(/\/chat\//);
  await expect(page.locator(tid("group-chat-input"))).toHaveValue(new RegExp(`^@SeatAll let's go to ${title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`));
});
