/**
 * This page's stream of Core's events, which its tabs share through a worker (src/workers/stream-worker.ts). A browser
 * without one for them, and the dev server, whose modules it can't take, have the stream in the page itself.
 *
 * The worker's version is its address, in which the build has a hash of its code. A browser knows a shared worker by that,
 * and keeps an old one for as long as a tab of before is open: that tab goes on with it, and one of another build starts
 * its own. So neither end ever hears the words of another version.
 */

import { readWhoIsSignedIn } from '@/hooks/use-auth';
import { isUnauthorizedError } from '@/lib/api/api-error';
import { CoreStream } from '@/lib/stream/core-stream';
import { PageStream, type Link, type SignedIn } from '@/lib/stream/page-stream';
import { Tabs, type FromTab, type ToTab } from '@/lib/stream/tabs';
import { makeUniqueToken } from '@/lib/utils/random';
import type { Here } from '@/workers/stream-worker';

/** The worker knows by a lock that a tab is gone, and a page has locks at a secure address alone. */
const SHARED = !import.meta.env.DEV && 'SharedWorker' in window && 'locks' in navigator;

function byTheWorker(tell: (said: ToTab) => void): Link {
  const { port } = new SharedWorker(new URL('../workers/stream-worker.ts', import.meta.url), { type: 'module' });
  port.onmessage = ({ data }: MessageEvent<ToTab>) => tell(data);
  const post = (said: Here | FromTab) => port.postMessage(said);
  const lock = `pilot.stream.${makeUniqueToken()}`;
  let leave!: () => void;
  const left = new Promise<void>((resolve) => (leave = resolve));
  const here = new Promise<void>((resolve) => {
    void navigator.locks.request(lock, () => {
      post({ type: 'here', lock });
      resolve();
      return left;
    });
  });
  return { say: (said) => void here.then(() => post(said)), leave };
}

function inThePage(tell: (said: ToTab) => void): Link {
  const { hear, leave } = new Tabs((watcher) => new CoreStream(watcher)).join(tell);
  return { say: hear, leave };
}

/** Core refused the stream, by its cookie. The read renews a sign-in that ran out, as any call does. */
async function readSignedIn(): Promise<SignedIn> {
  try {
    await readWhoIsSignedIn();
    return 'somebody';
  } catch (error) {
    return isUnauthorizedError(error) ? 'nobody' : 'unknown';
  }
}

export const pageStream = new PageStream(SHARED ? byTheWorker : inThePage, readSignedIn);
