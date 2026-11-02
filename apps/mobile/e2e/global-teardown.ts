import { seed } from "./seed";

export default async function globalTeardown() {
  seed("cleanup");
}
