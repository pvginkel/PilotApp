/**
 * Retry on a failed job with a tile of its own, the setup (D2, F26.4), where a worker's Resume is,
 * asking first in the app's one question (F67.1), its act Retry in the primary with the job's mark
 * under the mouse (F59.3). Retried, the tile is its line, quiet as a done work item's, an orange
 * triangle its icon, the time the retry's, the focus Retry had on its title. That a Retry places a
 * fresh setup, and the failed one's log opens the fresh one's, is tests/projects/create-project.spec.ts's,
 * a job's on a line job-retry.browser.test.tsx's.
 */

import { expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { cssColour } from 'pilot-ui/testing/colours';
import { held } from 'pilot-ui/testing/held';
import { boxOfItem } from '@/testing/item-box';
import { ADA } from '@/testing/on-timeline';
import { done, item, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const [SETUP, FRESH] = ['00000000-0000-4000-8000-0000000000b1', '00000000-0000-4000-8000-0000000000b2'];
const FAILED = work({ state: 'failed', pilots_own: true, setup: true, error: 'The model is overloaded.' });
const RETRIED = { ...FAILED, retried: { id: FRESH, at: '2026-10-20T09:40:00Z' } };

const setup = (session: typeof FAILED, over: Partial<TimelineItem> = {}) =>
  item({ id: SETUP, kind: 'work', form: 'work', title: 'Setting up the project', work: session, ...over });

/** The failed setup by its parts, its Retry's question among them. */
async function failed(retry: TimelineWrites['retry'] = writes().retry) {
  const { screen, root, redraw } = await boxOfItem(setup(FAILED), { writes: writes({ retry }) });
  const part = (name: string) => root.getByTestId(`timeline.${name}`);
  const ask = (name = '') => screen.getByTestId(`timeline.work.retry-ask${name}`);
  return { root, redraw, part, retry: part('work.retry'), ask: { root: ask(), yes: ask('.yes'), cancel: ask('.cancel') } };
}

test('failed, it says why and offers Retry alone, which can be acted on; it only asks, its act Retry in the primary with the job’s mark, and Esc drops the question, the focus back on Retry', async () => {
  const { root, part, retry, ask } = await failed();
  await expect.element(part('work.line')).toHaveTextContent('Failed · The model is overloaded.');
  await expect.element(part('work.row')).toHaveTextContent('Retry');
  expect(part('work.resume').query()).toBeNull();
  await expect.element(root).toHaveAttribute('data-state', 'open');
  await expect.element(root).toHaveAttribute('data-actionable', 'true');

  // Under the mouse its own icon stays: the act starts Pilot's work, and it alone has the job's mark.
  await retry.hover();
  expect(retry.css('.job-glyph').query()).toBeNull();
  await retry.click();
  await expect.element(ask.root).toHaveTextContent('RetryCancel');
  await expect.element(ask.yes).toHaveClass('btn-primary');
  await expect.element(ask.yes).toHaveAttribute('title', 'Retry the job: Pilot runs a fresh one for the same trigger');
  await expect.element(ask.cancel).toHaveFocus();
  await ask.yes.hover();
  await expect.element(ask.yes.css('.job-glyph')).toBeVisible();
  await expect.element(ask.yes.css('.lucide-rotate-cw')).not.toBeVisible();

  await userEvent.keyboard('{Escape}');
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(retry).toHaveFocus();
});

test('retried, it is its quiet line under an orange triangle, at the time of the retry, the focus on its title, with nothing left to act on', async () => {
  const write = held();
  const onRetry = vi.fn<TimelineWrites['retry']>(() => write.promise.then(() => RETRIED));
  const { root, redraw, part, retry, ask } = await failed(onRetry);
  await retry.click();
  await ask.yes.click();
  expect(onRetry.mock.calls).toEqual([[SETUP]]);
  // The timeline has read it retried, done by whoever retried it, by the time the act lands.
  await redraw(setup(RETRIED, { done: done({ cause: 'cancelled', by: ADA }) }));
  write.resolve();

  await expect.element(root).toHaveAttribute('data-state', 'retried');
  await expect.element(root).toHaveClass('collapsed', 'quiet');
  await expect.element(root).toHaveAttribute('data-actionable', 'false');
  for (const gone of [retry, ask.root, part('work.row'), part('work.line'), part('work.session-log'), part('line.undo')]) expect(gone.query()).toBeNull();
  await expect.element(part('line.title')).toHaveTextContent('Setting up the project');
  await expect.element(part('line.title')).toHaveFocus();
  const kind = part('line.kind');
  await expect.element(kind).toHaveAttribute('title', 'Retried as a new job');
  await expect.element(kind.css('svg')).toHaveClass('lucide-triangle-alert');
  expect(getComputedStyle(kind.element()).color).toBe(cssColour('hsl(var(--warning-text))'));
  await expect.element(part('line.time')).toHaveTextContent('11:40');
});
