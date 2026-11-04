// E2E-05: a plan whose day has gone by is a record, not a live booking (decided 2026-11-03). A past booked plan shows
// the photo card with "This plan was on …", the booking in grey with its code and never Directions or a cancellation
// window, and "Didn't answer" in place of Pending; "Plan it again" posts SeatAll's line in the group chat. A past draft
// says it was never booked, lists the places people voted on, and opens the private chat with "You never settled".
// Past plans sit under the Plans tab's Past chip, never under Upcoming. Nothing is booked or sent by the test.
import { expect, test } from "@playwright/test";

import { data } from "./seed";
import { signInAs, tid } from "./helpers";

test("a past booked plan is a grey record, and Plan it again offers it in the group chat", async ({ page }) => {
  const { people, past_booked_plan_id, past_group_conversation_id } = data();
  await signInAs(page, people.beste, `/plan/${past_booked_plan_id}`);
  await expect(page.locator(tid("plan-past-line"))).toHaveText(/^This plan was on \w+day, \w+ \d+$/, { timeout: 15000 });
  await expect(page.locator(tid("plan-past-hero"))).toContainText("Aba · 1 said yes");
  await expect(page.locator(tid("booking-past"))).toContainText("Confirmation code SA-E2EPST");
  await expect(page.locator(tid("booking-confirmed"))).toHaveCount(0);
  await expect(page.getByText("Directions")).toHaveCount(0);
  await expect(page.getByText(/Free to cancel|Cancel booking/)).toHaveCount(0);
  await expect(page.getByText("Didn't answer")).toBeVisible();
  await expect(page.getByText("Pending")).toHaveCount(0);

  await page.locator(tid("plan-again")).click();
  await expect(page).toHaveURL(new RegExp(`/chat/${past_group_conversation_id}`));
  await expect(page.getByText(/Last time you did Aba for 2 on a \w+day at \d/)).toBeVisible({ timeout: 15000 });
});

test("a past draft was never booked, and Plan it again opens the private chat with SeatAll's line", async ({ page }) => {
  const { people, past_draft_plan_id } = data();
  await signInAs(page, people.beste, `/plan/${past_draft_plan_id}`);
  await expect(page.locator(tid("plan-past-line"))).toContainText("it was never booked", { timeout: 15000 });
  const places = page.locator(tid("plan-past-places"));
  await expect(places).toContainText("Beatrix");
  await expect(places).toContainText("2 votes");
  await page.locator(tid("plan-again")).click();
  await expect(page).toHaveURL(/\/concierge/);
  await expect(page.getByText("You never settled on a place — want me to pick up where you left off?")).toBeVisible();
});

test("past plans are under the Past chip, never under Upcoming", async ({ page }) => {
  const { people, past_booked_plan_id, past_draft_plan_id } = data();
  await signInAs(page, people.beste, "/plans");
  await expect(page.locator(tid("plans-filter-past"))).toBeVisible({ timeout: 15000 });
  await expect(page.locator(tid(`plans-upcoming-${past_booked_plan_id}`))).toHaveCount(0);
  await page.locator(tid("plans-filter-past")).click();
  await expect(page.locator(tid(`plans-past-${past_booked_plan_id}`))).toBeVisible();
  await expect(page.locator(tid(`plans-past-${past_draft_plan_id}`))).toBeVisible();
});
