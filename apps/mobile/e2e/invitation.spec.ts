// E2E-02 (QA P-01, P-05): an unopened plan is an invitation; opening it moves it to Drafts, without answering.
import { expect, test } from "@playwright/test";

import { data } from "./seed";
import { signInAs, tid } from "./helpers";

test("opening an invitation moves it to Drafts", async ({ page }) => {
  const { people, invite_plan_id: plan, invite_title: title } = data();
  await signInAs(page, people.beste, "/plans");
  const card = page.locator(tid(`plans-invite-${plan}`));
  await expect(card).toBeVisible();
  await expect(card).toContainText(title);
  await expect(card).toContainText("Invited by Alberto");
  await expect(page.locator(tid(`plans-accept-${plan}`))).toHaveCount(0);           // no answering on the tab

  await card.click();
  await expect(page).toHaveURL(new RegExp(`/plan/${plan}`));
  await page.goBack();
  await expect(page.locator(tid(`plans-draft-${plan}`))).toBeVisible();
  await expect(page.locator(tid(`plans-invite-${plan}`))).toHaveCount(0);
  await expect(page.locator(tid(`plans-draft-${plan}`))).toContainText("Your answer needed");
});
