/**
 * A busy button (F148), a notice's Read: a press that writes disables its button at once and, once
 * the write has waited a third of a second, turns its icon into the spinner, Lucide's loader
 * turning, so that a quick write never flashes one. That one press writes at a time is
 * pilot-ui's use-press.browser.test.tsx's.
 */

import { expect, test, vi } from 'vitest';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { held } from 'pilot-ui/testing/held';
import { boxOfItem } from '@/testing/item-box';
import { ADA } from '@/testing/on-timeline';
import { done, item, prose } from '@/testing/timeline';
import { writes } from '@/testing/writes';

test('a notice’s Read is disabled at once and, once its write has waited, has the spinner in its icon’s place until the notice is read', async () => {
  stopClock();
  const write = held();
  const onRead = vi.fn<TimelineWrites['read']>(() => write.promise);
  const news = item({ kind: 'notice', title: 'News', body: [prose('The site opens in May.')] });
  const { root, read, redraw } = await boxOfItem(news, { writes: writes({ read: onRead }) });
  const [check, spinner] = [read.css('.lucide-check'), read.css('.lucide-loader-circle')];
  await expect.element(check).toBeVisible();

  await read.click();
  await expect.element(read).toBeDisabled();
  expect(onRead.mock.calls).toEqual([[news.id]]);
  await advance(332);
  expect(check.query()).not.toBeNull();
  expect(spinner.query()).toBeNull();
  await advance(1);
  await expect.element(spinner).toBeVisible();
  expect(check.query()).toBeNull();

  write.resolve();
  await redraw({ ...news, done: done({ cause: 'marked', by: ADA }) });
  await expect.element(root).toHaveAttribute('data-state', 'done');
  await expect.element(read).not.toBeInTheDocument();
});
