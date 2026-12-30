/**
 * What the line of a run says whose turn ended on a `halted:` line, its nudge owed (F135.3, F141.3,
 * D381): the reset it waits for or its next try, with the time, its day with it until that day has
 * come, whole on the narrowest phone too; "Paused" while its project is, as whatever holds the nudge;
 * and that it waits for its nudge where nothing holds it and no limit is named. Meanwhile it is open,
 * nothing on it moving, not one to act on, and offers Stop alone. How its session log says the same is
 * src/components/overlay/session-log-nudge.browser.test.tsx's; which it waits for, and until when, is
 * the server's to say, backend/tests/services/timeline/test_timeline_status_stops.py's, and that it
 * comes to the page tests/work/nudge.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { boxOfItem } from '@/testing/item-box';
import { item, work } from '@/testing/timeline';

type Work = NonNullable<TimelineItem['work']>;

const DAY = 24 * 60 * 60_000;
/** What it waits for: noon in Amsterdam on 21 October 2026. */
const AT = '2026-10-21T10:00:00Z';

const halted = (over: Partial<Work>) =>
  item({ kind: 'work', form: 'work', title: 'Surveying the stylesheets', work: work({ state: 'idle', nudge_owed: true, ...over }) });
const RESET = halted({ limit_wait: { kind: 'reset', at: AT } });
const RETRY = halted({ limit_wait: { kind: 'retry', at: AT } });

async function opened(which: TimelineItem) {
  const { root, redraw } = await boxOfItem(which);
  const part = (name: string) => root.getByTestId(`timeline.work.${name}`);
  return { root, redraw, line: part('line'), live: part('live'), row: part('row'), stop: part('stop'), cue: root.getByTestId('chat.cue'), dots: root.getByTestId('chat.cue.dots') };
}

test.each([
  { what: 'the reset its line names', which: RESET, words: 'Waiting for the usage limit’s reset ·' },
  { what: 'its next try where its line names none', which: RETRY, words: 'Waiting for a usage limit · tries again at' },
])('waits for $what, its line saying so with the time, its day with it until that day has come; open, nothing moving, not one to act on, Stop alone offered', async ({ which, words }) => {
  // The page's today is the day before.
  stopClock(Date.parse(AT) - DAY);
  const { root, line, live, row, stop, cue, dots } = await opened(which);
  await expect.element(line).toHaveAttribute('data-state', 'idle');
  await expect.element(cue).toHaveTextContent(`${words} 21 Oct, 12:00`);
  await expect.element(root).toHaveAttribute('data-state', 'open');
  await expect.element(root).toHaveAttribute('data-actionable', 'false');
  for (const none of [live, dots, row]) expect(none.query()).toBeNull();
  await expect.element(stop).toBeVisible();

  // The page left open into the day it names.
  await advance(DAY);
  await expect.element(cue).toHaveTextContent(`${words} 12:00`);
});

test('keeps the longest of its lines whole on a narrow phone, the time inside it', async () => {
  await page.viewport(360, 780);
  stopClock(Date.parse(AT) - DAY);
  const { line, cue } = await opened(RETRY);
  await expect.element(cue).toHaveTextContent('Waiting for a usage limit · tries again at 21 Oct, 12:00');
  const [box, time] = [boxOf(line), boxOf(cue.css('time'))];
  expect(time.width).toBeGreaterThan(0);
  expect(time.right).toBeLessThanOrEqual(box.right);
  expect(time.bottom).toBeLessThanOrEqual(box.bottom);
});

test('reads “Paused” while its project is, and what it waits for again at the resume', async () => {
  stopClock(AT);
  const { redraw, cue } = await opened(RETRY);
  const waiting = 'Waiting for a usage limit · tries again at 12:00';
  await expect.element(cue).toHaveTextContent(waiting);
  await redraw(halted({ held_reason: 'paused' }));
  await expect.element(cue).toHaveTextContent('Paused');
  await redraw(RETRY);
  await expect.element(cue).toHaveTextContent(waiting);
});

test('reads that it waits for its nudge where nothing holds it and its line names no limit', async () => {
  const { cue, dots } = await opened(halted({}));
  await expect.element(cue).toHaveTextContent('Waiting for its nudge');
  expect(dots.query()).toBeNull();
});
