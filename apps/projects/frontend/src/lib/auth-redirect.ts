/**
 * Where the browser goes to sign in and to sign out: Core's addresses, and its way to Keycloak.
 */

import type { paths } from '@/lib/api/generated/core-types';

const LOGIN = '/api/core/ui/auth/login' satisfies keyof paths;

export const LOGOUT_URL = '/api/core/ui/auth/logout' satisfies keyof paths;

/**
 * Build the login redirect URL with the current address preserved.
 * Encodes the current pathname, search params and hash so the user can be
 * redirected back after authentication.
 */
export function buildLoginUrl(): string {
  const currentPath = window.location.pathname + window.location.search + window.location.hash;
  const encodedRedirect = encodeURIComponent(currentPath);
  return `${LOGIN}?redirect=${encodedRedirect}`;
}
