/** The wait before something that had no answer is asked for again. */

/** The longest wait, in milliseconds. */
const MAX_RETRY_MS = 5000;

/** The wait before an attempt, the first after a failure being 1: it doubles from 1 s to MAX_RETRY_MS. */
export function retryDelay(attempt: number): number {
  return Math.min(1000 * 2 ** (attempt - 1), MAX_RETRY_MS);
}
