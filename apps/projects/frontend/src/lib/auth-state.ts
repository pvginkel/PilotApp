/** What the page knows of who is signed in, by its read of them (`use-auth.ts`). */

import { isForbiddenError, isUnauthorizedError } from '@/lib/api/api-error';
import type { components } from '@/lib/api/generated/core-types';

type Self = components['schemas']['UserInfoResponseSchema.581fb42'];

/**
 * Frontend user info model.
 * Fields map directly from the API response (already camelCase-compatible).
 */
export interface UserInfo {
  email: string | null;
  name: string | null;
  roles: string[];
  subject: string;
}

export interface AuthState {
  user: UserInfo | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  isUnauthenticated: boolean;
  /** True when /api/core/ui/auth/self returns 403 — user is authenticated but has no app roles. */
  isForbidden: boolean;
  /** Why the page can't say who is signed in; null once it has read them, since an open page stays open where a later read alone fails. */
  error: Error | null;
}

/** The read as TanStack Query holds it, which keeps its data where a later read fails. */
interface Read {
  data: Self | undefined;
  error: Error | null;
  isLoading: boolean;
}

export function authStateOf({ data, error, isLoading }: Read): AuthState {
  const user = data ? { email: data.email, name: data.name, roles: data.roles, subject: data.subject } : null;
  const is401 = error !== null && isUnauthorizedError(error);
  const is403 = error !== null && isForbiddenError(error);
  return {
    user,
    isLoading,
    isAuthenticated: user !== null,
    isUnauthenticated: !isLoading && is401,
    isForbidden: !isLoading && is403,
    // Only surface errors that are neither 401 nor 403 as actual failures
    error: user === null && !is401 && !is403 ? error : null,
  };
}
