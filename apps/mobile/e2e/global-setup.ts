import { request } from "@playwright/test";

import { save, seed } from "./seed";

export default async function globalSetup() {
  const api = await request.newContext();
  const ok = await api.get("http://localhost:8080/health").then((r) => r.ok()).catch(() => false);
  if (!ok) throw new Error("The API isn't running on :8080. Start make api, make booking and make web first.");
  save(seed("setup").split("\n").pop()!);
}
