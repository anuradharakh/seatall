// E2E-01: the landing screen signs a person in with an email and a password and lands on Home (S12c).
import { expect, test } from "@playwright/test";

import { credentialsFor, tid } from "./helpers";

test("sign in from the landing screen and land on Home", async ({ page }) => {
  const { email, password } = credentialsFor("beste");
  await page.goto("/");
  await expect(page.locator(tid("landing-screen"))).toBeVisible();
  await expect(page.getByText("See which friends are here")).toHaveCount(0);      // contacts sync was dropped (C3)
  await expect(page.getByText("Continue with Google")).toHaveCount(0);            // no Google sign-in
  await expect(page.locator(tid("landing-user-anyone"))).toHaveCount(0);          // and no list of people to pick from

  await page.locator(tid("login-email")).fill(email);
  await page.locator(tid("login-password")).fill(password);
  await page.locator(tid("login-submit")).click();
  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByText("Hey Beste,")).toBeVisible();

  await page.reload();                                                             // the cookie keeps them in
  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByText("Hey Beste,")).toBeVisible();
});

test("a wrong password says so plainly and stays on the landing screen", async ({ page }) => {
  // an email nobody has: the answer is the same as for a wrong password, and no real account collects a failed attempt (five in a row lock it)
  await page.goto("/");
  await page.locator(tid("login-email")).fill("nobody@example.com");
  await page.locator(tid("login-password")).fill("not-the-password");
  await page.locator(tid("login-submit")).click();
  await expect(page.locator(tid("login-error"))).toHaveText("Email or password is wrong");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.locator(tid("login-password"))).toHaveValue("");              // the wrong password is cleared
});

test("someone not signed in who opens a deep link is sent to the landing screen", async ({ page }) => {
  await page.goto("/plans");
  await expect(page.locator(tid("landing-screen"))).toBeVisible();
});
