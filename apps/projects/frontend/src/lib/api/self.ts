/** Who is signed in, which Core reads, and what the page makes of it for its own sign-in. */

import { queryOptions } from '@tanstack/react-query';
import createClient from 'openapi-fetch';
import { toApiError } from '@/lib/api/api-error';
import { appFetch, signIn } from '@/lib/api/fetch-extensions';
import type { paths } from '@/lib/api/generated/core-types';

const core = createClient<paths>({ baseUrl: '', fetch: appFetch });

/** Asks who is signed in; the answer says when the sign-in is to be renewed, too. */
export async function getSelf() {
  const result = await core.GET('/api/core/ui/auth/self');
  if (result.data) signIn.dueIn(result.data.renew_in);
  return result;
}

/** The read of who is signed in, kept for the session. */
export const selfQuery = queryOptions({
  queryKey: ['getAuthSelf'],
  queryFn: async () => {
    const result = await getSelf();
    if (result.error) throw toApiError(result.error, result.response.status);
    return result.data;
  },
  // Disable automatic retry for auth - the page's sign-in handles 401 specially
  retry: false,
  // Keep stale data during refetch to prevent flickering
  staleTime: Infinity,
  // Don't refetch on window focus - auth state is stable
  refetchOnWindowFocus: false,
});
