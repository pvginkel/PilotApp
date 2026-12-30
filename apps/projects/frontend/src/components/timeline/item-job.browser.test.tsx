/**
 * Pilot's job on the done line it follows from, off a phone (F59.1, F13.8): while it runs, its button
 * at the line's end beside the time, the pulsing dot, Pilot's mark and its title, shown always; once
 * ended, Pilot's mark first among the line's actions, under the mouse; neither adds height to the
 * line, and each opens the job's session log. On a work item's quiet line and on a phone it is
 * item.browser.test.tsx's, failed or stopped job-retry.browser.test.tsx's, in a head
 * item-head.browser.test.tsx's, and that an answer puts it on its line live tests/timeline/jobs.spec.ts's.
 */

import { expect, test } from 'vitest';
import { boxOf } from 'pilot-ui/testing/boxes';
import { lineOf } from '@/testing/item-line';
import { ADA, AT_PROJECT } from '@/testing/on-timeline';
import { block, done, item, work } from '@/testing/timeline';

const JOB = '00000000-0000-4000-8000-0000000000b1';
const NEXT = 'Deciding what is next';
const LOG = `${AT_PROJECT}/sessions/${JOB}`;

/** A question answered in its line, Pilot's job on it. */
const answered = (state: 'running' | 'idle') =>
  item({
    kind: 'question',
    title: 'Which lake?',
    body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question', answer: 'Lake Como', by: ADA, at: '2026-10-20T09:20:00Z' }) }],
    done: done({ by: ADA }),
    job: { id: JOB, title: NEXT, work: work({ state, pilots_own: true, environment: null }) },
  });

test('while it runs stands at the line’s end beside the time, the dot, Pilot’s mark and its title, shown with the mouse off the line, and opens its session log', async () => {
  const at = await lineOf(answered('running'));

  await expect.element(at.root).toHaveAttribute('data-state', 'done');
  expect(at.line.element().matches(':hover')).toBe(false);
  await expect.element(at.job).toBeVisible();
  await expect.element(at.job).toHaveAttribute('data-form', 'running');
  await expect.element(at.job).toHaveAttribute('data-state', 'running');
  await expect.element(at.job).toHaveTextContent(NEXT);
  await expect.element(at.pulse).toBeVisible();
  await expect.element(at.job.css('.avatar')).toBeVisible();
  expect(at.root.getByTestId('timeline.job.retry').query()).toBeNull();

  const [button, time, title] = [at.job, at.time, at.title].map(boxOf);
  expect(button!.left).toBeGreaterThan(title!.right - 1);
  expect(time!.left - button!.right).toBeGreaterThanOrEqual(0);
  expect(time!.left - button!.right).toBeLessThanOrEqual(10);

  await at.job.click();
  await expect.element(at.address).toHaveTextContent(LOG);
});

test('once ended is Pilot’s mark, first among the line’s actions under the mouse, the line as high as while it ran, and opens its session log', async () => {
  const at = await lineOf(answered('running'));
  await expect.element(at.job).toHaveAttribute('data-form', 'running');
  const running = boxOf(at.line).height;

  await at.redraw(answered('idle'));
  await expect.element(at.job).toHaveAttribute('data-form', 'ended');
  await expect.element(at.job).not.toBeVisible();
  expect(boxOf(at.line).height).toBe(running);

  await at.line.hover();
  await expect.element(at.job).toBeVisible();
  await expect.element(at.job).toHaveAccessibleName(`Pilot’s job: ${NEXT}`);
  expect(at.job.css('.avatar').query()).toBeNull();
  await expect.element(at.job.css('svg')).toHaveLength(1);
  expect(boxOf(at.job).left).toBeLessThan(boxOf(at.open).left);
  expect(boxOf(at.line).height).toBe(running);

  await at.job.click();
  await expect.element(at.address).toHaveTextContent(LOG);
});
