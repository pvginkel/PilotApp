/**
 * The writes of a timeline, which its container holds in the app, as calls of the test's own: those
 * it gives, and every other one refused with a `console.error` that names it, which fails the test,
 * so that no press writes what the test does not know of.
 */

import type { Kept } from '@/hooks/use-item-writes';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';

/** A write the test did not give, by its name. */
export const unexpected = (name: string) => (): Promise<never> => {
  console.error(`The test gave no write \`${name}\``);
  return Promise.reject(new Error(name));
};

export const writes = (over: Partial<TimelineWrites> = {}): TimelineWrites => ({
  answer: unexpected('answer'),
  done: unexpected('done'),
  offer: unexpected('offer'),
  read: unexpected('read'),
  send: unexpected('send'),
  reviewed: unexpected('reviewed'),
  undo: unexpected('undo'),
  request: unexpected('request'),
  takeOver: unexpected('takeOver'),
  cancel: unexpected('cancel'),
  stop: unexpected('stop'),
  resume: unexpected('resume'),
  close: unexpected('close'),
  retry: unexpected('retry'),
  fold: unexpected('fold'),
  unfold: unexpected('unfold'),
  resumeProject: unexpected('resumeProject'),
  stopConversation: unexpected('stopConversation'),
  ...over,
});

/** An answer the record holds, which the screens have read back once `readBack` settles: at once unless given. */
export const kept = (readBack: Promise<void> = Promise.resolve()): Kept => ({ readBack });
