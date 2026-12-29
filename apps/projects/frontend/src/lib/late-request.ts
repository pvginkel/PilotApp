/**
 * How long the page's requests have been under way, so that it can tell a connection that has gone
 * slow (F149): `lateRequest` holds while one has been for more than SLOW_MS. Every request of the
 * API client's is timed (`fetch-extensions.ts`) but the analysis dashboard's: its reads run up to
 * its engine's timeout by design (F154.5), and its writes share their routes.
 */

/** How long a request is under way before the connection counts as slow, in milliseconds. */
const SLOW_MS = 8000;

/** The analysis dashboard's routes, which the connection's speed is not told by. */
const DASHBOARD = '/api/projects/ui/dashboard/';

/** Each request under way, by a token of its own, and when it was sent (`performance.now()`). */
const sentAt = new Map<object, number>();
const listeners = new Set<() => void>();
let late = false;
let timer: ReturnType<typeof setTimeout> | undefined;

/** Whether a request is late, and, while one is under way and none is, a look when the oldest would be. */
function look(): void {
  clearTimeout(timer);
  const oldest = sentAt.size === 0 ? null : Math.min(...sentAt.values());
  const left = oldest === null ? 0 : oldest + SLOW_MS - performance.now();
  if (oldest !== null && left > 0) timer = setTimeout(look, left);
  const now = oldest !== null && left <= 0;
  if (now === late) return;
  late = now;
  for (const listener of listeners) listener();
}

/** Whether a request to the URL tells the connection's speed. */
export function tellsSpeed(url: string): boolean {
  return !new URL(url).pathname.startsWith(DASHBOARD);
}

/** The answer of a request sent at this moment, the request timed until it is answered or fails. */
export function timed<Answer>(answer: Promise<Answer>): Promise<Answer> {
  const token = {};
  sentAt.set(token, performance.now());
  look();
  return answer.finally(() => {
    sentAt.delete(token);
    look();
  });
}

/** Whether a request has been under way for more than SLOW_MS, for `useSyncExternalStore`. */
export const lateRequest = {
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  get: (): boolean => late,
};
