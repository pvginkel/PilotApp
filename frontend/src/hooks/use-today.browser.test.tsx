/** The viewer's today (`useToday()`), as a time on the page reads by it. */

import { afterEach, expect, test, vi } from 'vitest';
import { Time } from '@/components/shared/time';
import { useToday } from '@/hooks/use-today';
import { rowFormat } from '@/lib/utils/time-format';
import { advance } from '@/testing/clock';
import { mount } from '@/testing/mount';

const AT = '2026-10-20T09:00:00Z';
const MINUTE = 60_000;

function LastMessage() {
  return <Time at={AT} format={rowFormat(AT, useToday())} testId="time" />;
}

afterEach(() => {
  vi.useRealTimers();
});

test('turns within a minute of midnight on a page that stays open, a time on it with it, its full stamp its tooltip as before', async () => {
  // A minute before midnight in Amsterdam.
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'], now: new Date('2026-10-20T21:59:00Z') });
  const time = (await mount(<LastMessage />)).getByTestId('time');
  await expect.element(time).toHaveTextContent('11:00');
  const full = time.element().getAttribute('title');
  await advance(MINUTE - 1);
  expect(time.element().textContent).toBe('11:00');
  await advance(1);
  expect(time.element().textContent).toBe('Tue');
  expect(time.element().getAttribute('title')).toBe(full);
});
