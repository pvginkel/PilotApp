/**
 * The look for a newer version of the app than the page that is open has. A roll of the app's has Core end the page's
 * stream, so the look is at each return of it. The stream is back some seconds before the page's server answers, which is
 * asked until it does. The page then asks to be loaded again, once for each newer version.
 */

import type { Told } from 'pilot-core-frame';
import { retryDelay } from 'pilot-core-frame/retry-delay';

/** The version that the page's server has now, null where it has none to say, or that it doesn't answer. */
export type Served = { version: string | null } | 'away';

interface Watch {
  /** The version of the page that is open. */
  own: string;
  /** Whether the page's stream stands. */
  stream: Told<boolean>;
  served: () => Promise<Served>;
  reload: () => void;
}

/** Looks at each return of the stream, from the call on. */
export function watchVersion({ own, stream, served, reload }: Watch): void {
  let asked = own;
  // Counts the stream's breaks and returns: an answer that was asked for under an earlier one can be of before the roll.
  let turn = 0;
  const look = async () => {
    const at = turn;
    for (let attempt = 1; at === turn; attempt += 1) {
      const answer = await served();
      if (at !== turn) return;
      if (answer !== 'away') {
        const { version } = answer;
        if (version === null || version === own || version === asked) return;
        asked = version;
        reload();
        return;
      }
      await new Promise((resolve) => setTimeout(resolve, retryDelay(attempt)));
    }
  };
  stream.onChange(() => {
    turn += 1;
    if (stream.read()) void look();
  });
}

/** The commit that the page's server has in `version.json`, beside the page. A dev server has no such file, and answers with the page. */
export async function servedVersion(): Promise<Served> {
  try {
    const answer = await fetch(`${import.meta.env.BASE_URL}version.json`, { cache: 'no-store' });
    // What stands before a server that is away answers for it, with a status of these.
    if (answer.status >= 500) return 'away';
    if (answer.headers.get('Content-Type')?.startsWith('application/json') !== true) return { version: null };
    return (await answer.json()) as { version: string };
  } catch (error) {
    if (!(error instanceof TypeError)) throw error;
    return 'away';
  }
}
