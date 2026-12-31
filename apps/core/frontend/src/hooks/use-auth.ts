/**
 * Who is signed in, which Core reads: whether the page opens, and when its sign-in is to be renewed. It leads
 * nobody to the sign-in page: the fetch that it goes through does, once the sign-in is over.
 */

import { useQuery } from '@tanstack/react-query';
import { toApiError } from '@/lib/api/api-error';
import { signIn } from '@/lib/api/fetch-extensions';
import { api } from '@/lib/api/generated/client';
import { authStateOf, type AuthState } from '@/lib/auth-state';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

async function readSignedIn() {
  const { data, error, response } = await api.GET('/api/core/ui/auth/self');
  if (data === undefined) throw toApiError(error, response.status);
  signIn.dueIn(data.renew_in);
  return data;
}

export function useAuth(): { state: AuthState; readAgain: () => void } {
  const { data, error, isLoading, refetch } = useQuery({
    queryKey: ['getAuthSelf'],
    queryFn: readSignedIn,
    // The gate has a Retry of its own.
    retry: false,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  useUiStateInstrumentation('auth', { isLoading, error });
  return { state: authStateOf({ data, error }), readAgain: () => void refetch() };
}
