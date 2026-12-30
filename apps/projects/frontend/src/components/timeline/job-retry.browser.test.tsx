/**
 * Pilot's job on a line once it failed (F59.1): its button in the destructive colour, saying so, with
 * no dot, and Retry beside it, asking first in the app's one question (F26.8, F67.1), its act Retry in
 * the primary with the job's mark under the mouse (F59.3). The act puts the fresh job in its place,
 * the focus on its button from the keyboard; refused, it has the focus back and the failed job stands
 * as it stood. When a job offers Retry is src/hooks/use-work-acts.test.ts's, that the server places a
 * fresh one, live in an opened document's head, tests/timeline/jobs.spec.ts's, and a real refusal
 * through the same press tests/work/stop-resume.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { cssColour } from 'pilot-ui/testing/colours';
import { held } from 'pilot-ui/testing/held';
import { boxOfItem } from '@/testing/item-box';
import { ADA, AT_PROJECT } from '@/testing/on-timeline';
import { block, done, item, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const [JOB, FRESH] = ['00000000-0000-4000-8000-0000000000b1', '00000000-0000-4000-8000-0000000000b2'];
const NEXT = 'Deciding what is next';
const AT = '2026-10-20T09:20:00Z';
const FAILED = work({ state: 'failed', pilots_own: true, environment: null, error: 'The model is overloaded.' });
/** The failed job's session as its Retry answers with it. */
const RETRIED = { ...FAILED, retried: { id: FRESH, at: AT } };

/** A question answered in its line, Pilot's job on it. */
const answered = (id: string, session: NonNullable<TimelineItem['work']>) =>
  item({
    kind: 'question',
    title: 'Which lake?',
    body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question', answer: 'Lake Como', by: ADA, at: AT }) }],
    done: done({ by: ADA }),
    job: { id, title: NEXT, work: session },
  });

/** The line whose job failed, by the parts of the job, its Retry and the question under it. */
async function failed(retry: TimelineWrites['retry'] = writes().retry) {
  const { screen, redraw } = await boxOfItem(answered(JOB, FAILED), { writes: writes({ retry }) });
  const part = (name: string) => screen.getByTestId(`timeline.job${name}`);
  return { redraw, line: screen.getByTestId('timeline.line'), job: part(''), pulse: part('.pulse'), retry: part('.retry'), ask: part('.retry-ask'), yes: part('.retry-ask.yes'), cancel: part('.retry-ask.cancel') };
}

/** Presses the button from the keyboard. */
async function enter(button: Locator) {
  (button.element() as HTMLElement).focus();
  await userEvent.keyboard('{Enter}');
}

test('says so in the destructive colour with no dot, Retry beside it, which only asks: its act Retry in the primary with the job’s mark under the mouse, and Cancel, which gives Retry the focus back', async () => {
  const { line, job, pulse, retry, ask, yes, cancel } = await failed();

  expect(line.element().matches(':hover')).toBe(false);
  await expect.element(job).toBeVisible();
  await expect.element(job).toHaveAttribute('data-form', 'failed');
  await expect.element(job).toHaveTextContent(`${NEXT} · Failed`);
  expect(pulse.query()).toBeNull();
  expect(getComputedStyle(job.element()).color).toBe(cssColour('hsl(var(--destructive-text))'));
  await expect.element(retry).toBeVisible();
  await expect.element(retry).toHaveTextContent('Retry');
  // It only asks: under the mouse its icon stays.
  await retry.hover();
  expect(retry.css('.job-glyph').query()).toBeNull();
  await expect.element(retry.css('.lucide-rotate-cw')).toBeVisible();

  await retry.click();
  await expect.element(ask).toHaveTextContent('RetryCancel');
  await expect.element(yes).toHaveClass('btn-primary');
  await expect.element(yes).toHaveAttribute('title', 'Retry the job: Pilot runs a fresh one for the same trigger');
  await expect.element(cancel).toHaveFocus();
  // Its act starts Pilot's work: under the mouse its icon gives way to the job's mark.
  await yes.hover();
  await expect.element(yes.css('.job-glyph')).toBeVisible();
  await expect.element(yes.css('.lucide-rotate-cw')).not.toBeVisible();
  await cancel.click();
  await expect.element(ask).not.toBeInTheDocument();
  await expect.element(retry).toHaveFocus();
});

test('the act puts the fresh job in its place, its Retry and the question gone, the focus on its button from the keyboard', async () => {
  const write = held();
  const onRetry = vi.fn<TimelineWrites['retry']>(() => write.promise.then(() => RETRIED));
  const { redraw, job, retry, ask, yes, cancel } = await failed(onRetry);

  await enter(retry);
  await expect.element(cancel).toHaveFocus();
  await enter(yes);
  expect(onRetry.mock.calls).toEqual([[JOB]]);
  // The timeline holds the failed job's session as answered by the time the act lands, and reads the fresh one after it.
  await redraw(answered(JOB, RETRIED));
  write.resolve();
  await expect.element(job).toHaveFocus();
  await redraw(answered(FRESH, work({ pilots_own: true, environment: null })));
  await expect.element(job).toHaveAttribute('href', `${AT_PROJECT}/sessions/${FRESH}`);
  await expect.element(job).toHaveAttribute('data-form', 'running');
  await expect.element(job).toHaveFocus();
  expect(retry.query()).toBeNull();
  expect(ask.query()).toBeNull();
});

test('refused, the act pressed from the keyboard has the focus back once it is enabled again, and the failed job stands as it stood', async () => {
  const write = held();
  const { job, retry, yes } = await failed(() => write.promise.then(() => RETRIED));

  await retry.click();
  await enter(yes);
  await expect.element(yes).toBeDisabled();
  write.reject(new Error('Refused'));
  await expect.element(yes).toBeEnabled();
  await expect.element(yes).toHaveFocus();
  await expect.element(job).toHaveAttribute('data-form', 'failed');
  await expect.element(job).toHaveAttribute('href', `${AT_PROJECT}/sessions/${JOB}`);
});
