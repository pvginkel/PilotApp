/**
 * Core's API as the page calls it, for the sign-in and for the person who is signed in, since Core
 * has both. What else the page asks for is this app's own backend's, whose client is generated.
 */

import createClient from 'openapi-fetch';
import { toApiError } from '@/lib/api/api-error';
import { appFetch } from '@/lib/api/fetch-extensions';
import type { paths } from '@/lib/api/generated/core-types';

export const core = createClient<paths>({ baseUrl: '', fetch: appFetch });

/** What Core answers a call with. A call that fails is thrown as the generated hooks throw theirs, with its status. */
export async function answerOf<Answer>(call: Promise<{ data?: Answer; error?: unknown; response: Response }>): Promise<Answer> {
  const { data, error, response } = await call;
  if (data === undefined) throw toApiError(error, response.status);
  return data;
}
