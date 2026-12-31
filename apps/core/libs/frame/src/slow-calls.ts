/**
 * How long a page's calls have been under way, by which it tells a connection that has gone slow (F149). A page has only
 * those timed that say how fast that is: one that takes its time by design is none.
 */

import { told, type Told } from './told';

/** How long a call is under way before the connection counts as slow, in milliseconds. */
const SLOW_MS = 8000;

export interface CallTimes {
  /** The answer to a call that is sent at this moment, timed until it is there or has failed. */
  timed: <Answer>(answer: Promise<Answer>) => Promise<Answer>;
  /** Whether one has been under way for longer than that. */
  slow: Told<boolean>;
}

export function callTimes(): CallTimes {
  /** When each call that is under way was sent, in their order. */
  const sent = new Map<object, number>();
  const { tell, ...slow } = told(false);
  let timer: ReturnType<typeof setTimeout> | undefined;

  const look = () => {
    clearTimeout(timer);
    const [oldest] = sent.values();
    const left = oldest === undefined ? Infinity : oldest + SLOW_MS - performance.now();
    // Looks again when the oldest would be slow.
    if (left > 0 && left < Infinity) timer = setTimeout(look, left);
    tell(left <= 0);
  };

  const timed = <Answer>(answer: Promise<Answer>): Promise<Answer> => {
    const call = {};
    sent.set(call, performance.now());
    look();
    return answer.finally(() => {
      sent.delete(call);
      look();
    });
  };
  return { timed, slow };
}
