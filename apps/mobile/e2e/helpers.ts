import { expect, Page } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

const API = process.env.E2E_API_URL ?? "http://localhost:8080";
const API_DIR = join(__dirname, "..", "..", "api");

/** The email and the shared password of one of the five people who can sign in, from the same git-ignored files the seed reads. */
export function credentialsFor(handle: string): { email: string; password: string } {
  const accounts = join(API_DIR, "seed", "accounts.local.json");
  const emails: Record<string, string> = existsSync(accounts) ? JSON.parse(readFileSync(accounts, "utf8")) : {};
  const env = readFileSync(join(API_DIR, ".env"), "utf8").match(/^SEATALL_PASSWORD=(.*)$/m);
  const password = (process.env.SEATALL_PASSWORD ?? env?.[1] ?? "").trim().replace(/^['"]|['"]$/g, "");
  if (!password) throw new Error("SEATALL_PASSWORD is not set (apps/api/.env), so the browser tests cannot sign in");
  return { email: emails[handle] ?? `${handle}@example.com`, password };
}

/** Sign in as a person the way the app does: the email and password go to the API, which sets the session cookie in this browser. */
export async function signInAs(page: Page, userId: string, path = "/home") {
  const users: { user_id: string; handle: string }[] = await (await page.request.get(`${API}/users`)).json();
  const handle = users.find((u) => u.user_id === userId)?.handle;
  if (!handle) throw new Error(`no seeded person has the id ${userId}`);
  const res = await page.request.post(`${API}/api/auth/login`, { data: credentialsFor(handle) });
  expect(res.ok(), `signing in as ${handle}`).toBeTruthy();
  await page.goto(path);
}

/** React Native Web turns testID into data-testid. */
export const tid = (id: string) => `[data-testid="${id}"]`;
