/**
 * A page's calls to a backend for which somebody has to be signed in. A sign-in runs out every few minutes and is
 * renewed ahead of that, but a call can come too late all the same, as one from a page that slept. It then waits for a
 * renewal and is sent once more. Everyone who waits for a renewal waits for the same one.
 */

import { retryDelay } from './retry-delay';

/** What a call's answer says of the sign-in: it has run out, the server can't check one yet, or neither. */
export type Verdict = 'run out' | 'not checked yet' | 'answered';

export interface SignedInCalls {
  /** Whether the sign-in is renewed, else it is over. */
  renew: () => Promise<boolean>;
  /**
   * The answer to a call, which `send` sends and `verdictOf` judges. Where the sign-in had run out, the
   * call waits for a renewal and is sent once more, and where the server can't check one yet, again
   * until it can. Where the sign-in is over, it is the answer that the call had.
   */
  call: <Answer>(send: () => Promise<Answer>, verdictOf: (answer: Answer) => Promise<Verdict>) => Promise<Answer>;
  /** The answer to a request, sent so, its body with it each time. */
  send: (request: Request) => Promise<Response>;
}

const pause = (milliseconds: number) => new Promise<void>((resolve) => setTimeout(resolve, milliseconds));

async function verdictOf(response: Response): Promise<Verdict> {
  if (response.status === 401) return 'run out';
  if (response.status !== 503) return 'answered';
  const body = (await response.clone().json().catch(() => null)) as { code?: string } | null;
  return body?.code === 'SIGN_IN_UNAVAILABLE' ? 'not checked yet' : 'answered';
}

/** `ask` asks for one renewal, and says whether the sign-in was renewed or is over. */
export function signedInCalls(ask: () => Promise<boolean>): SignedInCalls {
  let renewals = 0;
  let underWay: Promise<boolean> | null = null;

  const askOnce = async () => {
    const renewed = await ask();
    if (renewed) renewals += 1;
    return renewed;
  };
  const renew = () => {
    underWay ??= askOnce().finally(() => {
      underWay = null;
    });
    return underWay;
  };

  const call: SignedInCalls['call'] = async (send, verdictOf) => {
    let renewed = false;
    for (let attempt = 1; ; ) {
      const before = renewals;
      const answer = await send();
      const verdict = await verdictOf(answer);
      if (verdict === 'not checked yet') {
        await pause(retryDelay(attempt++));
        continue;
      }
      if (verdict === 'answered' || renewed) return answer;
      // A renewal that came while the call was on its way is the one it needs.
      renewed = renewals !== before || (await renew());
      if (!renewed) return answer;
    }
  };

  const send = async (request: Request) => {
    // Read here, since a request gives its body once and may be sent again.
    const body = request.method === 'GET' || request.method === 'HEAD' ? undefined : await request.arrayBuffer();
    return call(() => fetch(new Request(request, { body })), verdictOf);
  };

  return { renew, call, send };
}
