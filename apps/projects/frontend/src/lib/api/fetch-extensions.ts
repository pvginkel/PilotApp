/**
 * The fetch the API clients, the generated one (`scripts/generate-api.js`) and Core's (`core.ts`), send
 * every request through: the browser's, kept signed in (`sign-in.ts`), each request that tells the
 * connection's speed timed on its way (`late-request.ts`).
 */

import createClient from 'openapi-fetch';
import type { paths } from '@/lib/api/generated/core-types';
import { buildLoginUrl } from '@/lib/auth-redirect';
import { tellsSpeed, timed } from '@/lib/late-request';
import { SignIn, type Renewal, type Verdict } from '@/lib/sign-in';

/** How long Core has for its answer, in milliseconds: longer than it waits for Keycloak itself. */
const RENEWAL_MS = 15_000;

/** For the renewal alone, which waits for no other. */
const core = createClient<paths>({ baseUrl: '' });

async function askForRenewal(): Promise<Renewal> {
  try {
    const { data, response } = await core.POST('/api/core/ui/auth/renew', { signal: AbortSignal.timeout(RENEWAL_MS) });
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

export function appFetch(request: Request): Promise<Response> {
  const answer = answered(request);
  return tellsSpeed(request.url) ? timed(answer) : answer;
}

async function answered(request: Request): Promise<Response> {
  // Read here, since a request gives its body once and may be sent again.
  const body = request.method === 'GET' ? undefined : await request.arrayBuffer();
  return signIn.call(() => fetch(new Request(request, { body })), verdictOf);
}
