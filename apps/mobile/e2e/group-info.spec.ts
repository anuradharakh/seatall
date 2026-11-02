// E2E-03 (QA E7, B-V6): Group info from the chat title: add a member, hand on admin, then leave.
import { expect, test } from "@playwright/test";

import { data } from "./seed";
import { signInAs, tid } from "./helpers";

test("add a member, hand on admin and leave a group", async ({ page }) => {
  const d = data();
  await signInAs(page, d.people.beste, `/chat/${d.group_conversation_id}?groupId=${d.group_id}`);
  await expect(page.locator(tid("chat-title"))).toContainText("info ›");           // a button once the group has loaded
  await page.locator(tid("chat-title")).click();
  await expect(page).toHaveURL(new RegExp(`/group/${d.group_id}`));
  await expect(page.locator(tid("group-info"))).toContainText("You're admin");

  // the admin can't leave while others are in it
  await page.locator(tid("group-info-leave")).click();
  await expect(page.locator(tid("group-leave-sheet"))).toContainText("Make someone else admin first");
  await expect(page.locator(tid("group-leave-confirm"))).toHaveAttribute("aria-disabled", "true");
  await page.getByText("Stay", { exact: true }).click();

  await page.locator(tid("group-info-add")).click();
  await page.locator(tid("group-add-minhae")).click();
  await expect(page.locator(tid("group-member-minhae"))).toBeVisible();

  await page.locator(tid("group-member-alberto")).click();
  await page.locator(tid("group-make-admin")).click();
  await expect(page.locator(tid("group-info"))).toContainText("Alberto is admin");

  await page.locator(tid("group-info-leave")).click();
  await page.locator(tid("group-leave-confirm")).click();
  await expect(page).toHaveURL(/\/friends$/);
  await expect(page.getByText(`You left ${d.group_name}`)).toBeVisible();               // the toast
  await expect(page.locator(tid(`group-card-${d.group_id}`))).toHaveCount(0);           // gone from your groups
});
