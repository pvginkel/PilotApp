/** The time counted by the wall clock (use-now.ts), as a timed wait's due time is: each interval, and at once when the page comes back into view. */

import { afterEach, expect, test, vi } from 'vitest';
import { useNow } from '@/hooks/use-now';
import { advance } from '@/testing/clock';
import { mount } from '@/testing/mount';

const MINUTE = 60_000;
/** How often the time is counted, a timed wait's. */
const TICK = 15_000;
const START = Date.parse('2026-10-20T09:00:00Z');
const DUE = START + 7 * MINUTE;

function Due() {
  return <p data-testid="due">{(DUE - useNow(TICK)) / MINUTE}</p>;
}

afterEach(() => {
  vi.useRealTimers();
});

test('counts by the wall clock, and again as the page comes back into view, a page that lived through a suspend among them', async () => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'], now: START });
  const due = (await mount(<Due />)).getByTestId('due').element();
  expect(due.textContent).toBe('7');
  await advance(TICK - 1);
  expect(due.textContent).toBe('7');
  await advance(1);
  expect(due.textContent).toBe('6.75');

  // The wall clock moves on while the page's timers stand, as across a phone's suspend.
  vi.setSystemTime(DUE + 5 * MINUTE);
  await advance(0);
  expect(due.textContent).toBe('6.75');
  document.dispatchEvent(new Event('visibilitychange'));
  await advance(0);
  expect(due.textContent).toBe('-5');
});
