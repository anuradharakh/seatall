import { Page } from "@playwright/test";

/** Sign in as a test person the way the app remembers it until real login (S12): the user id in the browser. */
export async function signInAs(page: Page, userId: string, path = "/home") {
  await page.goto("/");
  await page.evaluate((id) => localStorage.setItem("seatall.user_id", id), userId);
  await page.goto(path);
}

/** React Native Web turns testID into data-testid. */
export const tid = (id: string) => `[data-testid="${id}"]`;
