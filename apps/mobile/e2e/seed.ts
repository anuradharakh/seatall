// Runs apps/api/scripts/e2e_seed.py with the API's own virtualenv, and shares what it made with the tests.
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const API = join(__dirname, "..", "..", "api");
const DATA = join(__dirname, ".e2e-data.json");

export type E2EData = {
  run: string;
  people: Record<"beste" | "alberto" | "minhae" | "anu", string>;
  invite_plan_id: string; invite_title: string;
  group_id: string; group_name: string; group_conversation_id: string;
  past_booked_plan_id: string; past_draft_plan_id: string; past_group_conversation_id: string;
};

export function seed(command: "setup" | "cleanup"): string {
  return execFileSync(join(API, ".venv", "bin", "python"), ["-m", "scripts.e2e_seed", command], { cwd: API, encoding: "utf8" }).trim();
}

export const save = (json: string) => writeFileSync(DATA, json);
export const data = (): E2EData => JSON.parse(readFileSync(DATA, "utf8"));
