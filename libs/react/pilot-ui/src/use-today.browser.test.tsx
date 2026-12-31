/** The viewer's today (`useToday()`), as a time on the page reads by it. */

import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { advance, stopClock } from './testing/clock';
import { Time } from './time';
import { clockFormat } from './time-format';
import { useToday } from './use-today';

const AT = '2026-10-20T09:00:00Z';
const MINUTE = 60_000;

function LastMessage() {
  return <Time at={AT} format={clockFormat(AT, useToday())} testId="time" />;
}

test('turns within a minute of midnight on a page that stays open, a time on it with it, its full stamp its tooltip as before', async () => {
  // A minute before midnight in Amsterdam.
  stopClock('2026-10-20T21:59:00Z');
  const time = (await render(<LastMessage />)).getByTestId('time');
  await expect.element(time).toHaveTextContent('11:00');
  const full = time.element().getAttribute('title');
  await advance(MINUTE - 1);
  expect(time.element().textContent).toBe('11:00');
  await advance(1);
  expect(time.element().textContent).toBe('20 Oct, 11:00');
  expect(time.element().getAttribute('title')).toBe(full);
});
