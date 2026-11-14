// Where the API is. Unset: the local API on :8080. Set to an empty string (the production build): the same address that
// served the page, because the API serves the web app, so the sign-in cookie never has to cross sites.
export const API_BASE_URL =
  process.env.EXPO_PUBLIC_API_BASE_URL ?? "http://localhost:8080";
