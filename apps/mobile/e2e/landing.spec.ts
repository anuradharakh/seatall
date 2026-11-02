// E2E-01: the landing screen signs a test person in and lands on Home.
import { expect, test } from "@playwright/test";

import { data } from "./seed";
import { tid } from "./helpers";

test("sign in from the landing screen and land on Home", async ({ page }) => {
  const { people } = data();
  await page.goto("/");
  await page.evaluate(() => localStorage.removeItem("seatall.user_id"));
  await page.goto("/");
  await expect(page.locator(tid("landing-screen"))).toBeVisible();
  await expect(page.getByText("See which friends are here")).toHaveCount(0);      // contacts sync was dropped (C3)
  await page.locator(tid("landing-sign-in")).click();
  await page.locator(tid(`landing-user-${people.beste}`)).click();
  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByText("Hey Beste,")).toBeVisible();
});
