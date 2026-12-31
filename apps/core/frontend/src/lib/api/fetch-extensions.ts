/**
 * The fetch the generated API client (`scripts/generate-api.js`) sends every request through: the browser's,
 * kept signed in (`sign-in.ts`), each request timed on its way, the wait for a renewal with it.
 */

import createClient from 'openapi-fetch';
import { callTimes } from 'pilot-core-frame';
import type { paths } from '@/lib/api/generated/types';
import { buildLoginUrl } from '@/lib/auth-redirect';
import { SignIn, type Renewal, type Verdict } from '@/lib/sign-in';

/** How long Core has for its answer, in milliseconds: longer than it waits for Keycloak itself. */
const RENEWAL_MS = 15_000;

/** For the renewal alone, which waits for no other. */
const renewing = createClient<paths>({ baseUrl: '' });

async function askForRenewal(): Promise<Renewal> {
  try {
    const { data, response } = await renewing.POST('/api/core/ui/auth/renew', { signal: AbortSignal.timeout(RENEWAL_MS) });
    if (data) return { renewIn: data.renew_in };
    return response.status === 401 ? 'refused' : 'unanswered';
  } catch {
    // No connection, or none that answers in time.
    return 'unanswered';
  }
}

/** This page's sign-in. */
export const signIn = new SignIn(askForRenewal, () => {
  window.location.href = buildLoginUrl();
});

async function verdictOf(response: Response): Promise<Verdict> {
  if (response.status === 401) return 'run out';
  if (response.status !== 503) return 'answered';
  const body = (await response.clone().json().catch(() => null)) as { code?: string } | null;
  return body?.code === 'SIGN_IN_UNAVAILABLE' ? 'not checked yet' : 'answered';
}

const calls = callTimes();

/** Whether a call of the page's own is under way for so long that the connection counts as slow. */
export const ownCallSlow = calls.slow;

export const appFetch = (request: Request): Promise<Response> => calls.timed(answered(request));

async function answered(request: Request): Promise<Response> {
  // Read here, since a request gives its body once and may be sent again.
  const body = request.method === 'GET' ? undefined : await request.arrayBuffer();
  return signIn.call(() => fetch(new Request(request, { body })), verdictOf);
}
