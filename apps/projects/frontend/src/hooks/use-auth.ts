/**
 * Custom hook for authentication state management.
 * Reads who is signed in from Core.
 */

import { useQuery } from '@tanstack/react-query';
import { selfQuery } from '@/lib/api/self';
import { authStateOf, type AuthState } from '@/lib/auth-state';

/**
 * Result type for the useAuth hook.
 */
export interface UseAuthResult extends AuthState {
  refetch: () => void;
}

/**
 * Hook for fetching and managing authentication state.
 *
 * Key behaviors:
 * - Fetches user info from /api/core/ui/auth/self on mount
 * - Distinguishes between 401 (unauthenticated) and other errors
 * - Does not auto-redirect; the fetch it goes through leads to the login once the sign-in is over
 * - Disables automatic retries for auth check (we handle manually)
 */
export function useAuth(): UseAuthResult {
  const { data, error, isLoading, refetch } = useQuery(selfQuery);

  return { ...authStateOf({ data, error, isLoading }), refetch: () => void refetch() };
}
