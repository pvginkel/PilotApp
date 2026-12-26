/**
 * The progress button on an open work item (F145.2, F145.3), in the row under its line: the plan's donut
 * and the first step in progress by its label, ", …" when more are, else as the plan's step button
 * reads. It shows on every open item that published its steps: while Stop asks, and stopped, held,
 * resumed, failed or halted at its turn's end, before Resume and Close where the item has them; no row
 * without it on one that runs, and none on the done line. The button and its popover are
 * src/components/shared/steps-button.browser.test.tsx's, and that a run's steps reach the open page,
 * tests/work/progress.spec.ts's.
 */

import { expect, test } from 'vitest';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOfItem } from '@/testing/item-box';
import { ADA } from '@/testing/on-timeline';
import { done, item, work } from '@/testing/timeline';

type Work = NonNullable<TimelineItem['work']>;
type Step = Work['progress'][number];

const AT = '2026-10-20T09:20:00Z';

const step = (code: string, state: Step['state']): Step => ({ code, label: `Step ${code}`, state, why: null });
const STEPS = [step('a', 'done'), step('b', 'active')];

const running = (session: Work, over: Partial<TimelineItem> = {}) => item({ kind: 'work', form: 'work', title: 'Running slice 034', work: session, ...over });

/** The work item by the parts of its row, redrawn as its session next stands. */
async function opened(session: Work) {
  const { screen, root, redraw } = await boxOfItem(running(session));
  const part = (name: string) => screen.getByTestId(`timeline.work.${name}`);
  const row = part('row');
  return {
    root,
    redraw,
    now: (next: Work) => redraw(running(next)),
    row,
    progress: part('progress'),
    ring: () => part('progress.ring').css('circle').elements().map((circle) => circle.getAttribute('class')),
    stop: part('stop'),
    ask: { root: part('stop-ask'), cancel: part('stop-ask.cancel') },
    /** The test ids of the row's buttons, in order. */
    buttons: () => row.css('button').elements().map((button) => button.getAttribute('data-testid')),
  };
}

test('reads the first step in progress, “, …” when more are, else as the plan’s button does, beside the donut of its steps; no row before the run lists any', async () => {
  const { now, row, progress, ring } = await opened(work());
  expect(row.query()).toBeNull();

  const cases: { steps: Step[]; reading: string; parts: string[]; title: string }[] = [
    { steps: [step('a', 'done'), step('b', 'active'), step('c', 'pending')], reading: 'Step b', parts: ['done', 'now', 'rest'], title: '1 of 3 steps done · in progress: Step b' },
    { steps: [step('a', 'done'), step('b', 'active'), step('c', 'active')], reading: 'Step b, …', parts: ['done', 'now'], title: '1 of 3 steps done · in progress: Step b; Step c' },
    { steps: [step('a', 'pending'), step('b', 'pending')], reading: 'Not started', parts: ['rest'], title: '0 of 2 steps done' },
    { steps: [step('a', 'done'), step('b', 'pending')], reading: '1 of 2 done', parts: ['done', 'rest'], title: '1 of 2 steps done' },
    { steps: [step('a', 'done'), step('b', 'done')], reading: 'All steps done', parts: ['done'], title: '2 of 2 steps done' },
  ];
  for (const { steps, reading, parts, title } of cases) {
    await now(work({ progress: steps }));
    await expect.element(progress).toHaveTextContent(reading);
    await expect.element(row).toHaveTextContent(reading);
    await expect.element(progress).toHaveAttribute('title', title);
    await expect.element(progress).toHaveAttribute('aria-expanded', 'false');
    expect(ring(), reading).toEqual(parts);
  }

  // The list emptied, the row goes with it.
  await now(work());
  expect(row.query()).toBeNull();
});

test('stays in the row while Stop asks and once it is cancelled', async () => {
  const { progress, stop, ask } = await opened(work({ progress: STEPS }));
  await stop.click();
  await expect.element(ask.root).toBeVisible();
  await expect.element(progress).toHaveTextContent('Step b');
  await ask.cancel.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(progress).toHaveTextContent('Step b');
});

const [PROGRESS, RESUME, CLOSE] = ['progress', 'resume', 'close'].map((name) => `timeline.work.${name}`);

for (const [what, session, expected] of [
  ['one that runs, alone', {}, [PROGRESS]],
  ['a stopped one, before Resume and Close', { state: 'stopped', stopped_at: AT, stopped_by: ADA }, [PROGRESS, RESUME, CLOSE]],
  ['one whose start the pause holds, alone', { state: 'held', held_reason: 'paused' }, [PROGRESS]],
  ['one whose turn ended in error, before Resume and Close', { state: 'failed', error: 'The model is overloaded.' }, [PROGRESS, RESUME, CLOSE]],
  ['one halted at its turn’s end, alone', { state: 'idle', nudge_owed: true, held_reason: 'week_halt' }, [PROGRESS]],
] satisfies [string, Partial<Work>, (string | undefined)[]][]) {
  test(`stands in the row of ${what}`, async () => {
    const { progress, buttons } = await opened(work({ progress: STEPS, ...session }));
    await expect.element(progress).toHaveTextContent('Step b');
    expect(buttons()).toEqual(expected);
  });
}

test('is gone from the item’s done line, its row with it', async () => {
  const { root, redraw, progress, row } = await opened(work({ progress: STEPS }));
  await expect.element(progress).toBeVisible();
  await redraw(running(work({ state: 'idle', progress: STEPS }), { done: done({ cause: 'turn_ended' }) }));
  await expect.element(root).toHaveAttribute('data-state', 'done');
  expect(progress.query()).toBeNull();
  expect(row.query()).toBeNull();
});
