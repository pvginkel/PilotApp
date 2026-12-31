/** When the page looks for what is due by the date (awake.ts): at each beat, as far ahead as the last one took, and at once at what a browser tells as a page wakes. */

import { advance, setDate, stopClock } from 'pilot-ui/testing/clock';
import { expect, test, vi } from 'vitest';
import { whileOpen } from '@/lib/awake';

const START = Date.parse('2026-05-04T10:00:00Z');
const SECOND = 1000;

/** A page opened on a stopped clock; the dates by which it did what is due since the last asking, in seconds after its opening. */
function opened() {
  stopClock(START);
  const look = vi.fn<(date: number) => void>();
  whileOpen(look);
  return () => look.mock.calls.splice(0).map(([date]) => (date - START) / SECOND);
}

test('the page looks every five seconds, for what is due before the next', async () => {
  const looked = opened();
  await advance(4_999);
  expect(looked()).toEqual([]);
  await advance(1);
  expect(looked()).toEqual([10]);
  await advance(10 * SECOND);
  expect(looked()).toEqual([15, 20]);
});

test('a page that its browser gives a minute for a beat looks a minute ahead, and one that has its own again five seconds', async () => {
  const looked = opened();
  await advance(5 * SECOND);
  setDate(START + 60 * SECOND);
  await advance(5 * SECOND);
  expect(looked()).toEqual([10, 125]);
  await advance(5 * SECOND);
  expect(looked()).toEqual([75]);
});

test('a date that was set back has the page look no less far ahead than a beat', async () => {
  const looked = opened();
  setDate(START - 3600 * SECOND);
  await advance(5 * SECOND);
  expect(looked()).toEqual([-3590]);
});

test.each<[what: string, target: EventTarget, wake: string]>([
  ['is in sight', document, 'visibilitychange'],
  ['runs again', document, 'resume'],
  ['is shown anew', window, 'pageshow'],
  ['has the focus', window, 'focus'],
  ['has the network', window, 'online'],
])('a page that slept looks at once as its browser says that it %s, no timer having run', (_, target, wake) => {
  const looked = opened();
  setDate(START + 3600 * SECOND);
  expect(looked()).toEqual([]);
  target.dispatchEvent(new Event(wake));
  expect(looked()).toEqual([3600]);
});
