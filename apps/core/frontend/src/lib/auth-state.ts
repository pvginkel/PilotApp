/** What the page makes of its read of who is signed in (`use-auth.ts`). */

import { isForbiddenError, isUnauthorizedError } from '@/lib/api/api-error';
import type { components } from '@/lib/api/generated/types';

type SignedIn = components['schemas']['UserInfoResponseSchema.581fb42'];

/**
 * Whether the page opens, or why it doesn't: nobody can say yet, somebody who is not signed in on their way to
 * the sign-in page among them; the account lacks the role; or the read failed, with the status it was answered,
 * undefined for none.
 */
export type AuthState = { is: 'unknown' } | { is: 'signed in' } | { is: 'without the role' } | { is: 'failed'; status: number | undefined };

/** The read as TanStack Query holds it, which keeps its data where a later read fails. */
interface Read {
  data: SignedIn | undefined;
  error: (Error & { status?: number }) | null;
}

export function authStateOf({ data, error }: Read): AuthState {
  if (error !== null && isForbiddenError(error)) return { is: 'without the role' };
  // An open page stays open where a later read alone fails.
  if (data !== undefined) return { is: 'signed in' };
  if (error === null || isUnauthorizedError(error)) return { is: 'unknown' };
  return { is: 'failed', status: error.status };
}
