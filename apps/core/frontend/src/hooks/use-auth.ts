/**
 * Who is signed in, which Core reads: whether the page opens, and when its sign-in is to be renewed. It leads
 * nobody to the sign-in page: the fetch that it goes through does, once the sign-in is over.
 */

import { useQuery } from '@tanstack/react-query';
import { toApiError } from '@/lib/api/api-error';
import { signIn } from '@/lib/api/fetch-extensions';
import { api } from '@/lib/api/generated/client';
import { authStateOf, type AuthState } from '@/lib/auth-state';
import { queryClient } from '@/lib/query-client';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

const SIGNED_IN = {
  queryKey: ['getAuthSelf'],
  queryFn: async () => {
    const { data, error, response } = await api.GET('/api/core/ui/auth/self');
    if (data === undefined) throw toApiError(error, response.status);
    signIn.dueIn(data.renew_in);
    return data;
  },
  // Whoever asks has a way of their own to ask again: the gate its Retry.
  retry: false,
};

/** Reads it anew, outside a component. */
export const readWhoIsSignedIn = () => queryClient.fetchQuery({ ...SIGNED_IN, staleTime: 0 });

export function useAuth(): { state: AuthState; readAgain: () => void } {
  const { data, error, isLoading, refetch } = useQuery({
    ...SIGNED_IN,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  useUiStateInstrumentation('auth', { isLoading, error });
  return { state: authStateOf({ data, error }), readAgain: () => void refetch() };
}
