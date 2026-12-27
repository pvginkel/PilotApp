/**
 * App-owned fetch — what the generated API client sends every request through
 * (scripts/generate-api.js). Modify this file to watch or change the app's requests.
 * This file is never overwritten by template updates.
 */
export function appFetch(request: Request): Promise<Response> {
  return fetch(request);
}
