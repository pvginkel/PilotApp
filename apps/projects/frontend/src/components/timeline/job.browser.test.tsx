/** Pilot's job on the line it follows from (F59.1) while it waits its turn behind the job before it (F59.2), and once it runs. */

import { expect, test } from 'vitest';
import { JobButton } from '@/components/timeline/job';
import { heldReasonLabel } from '@/lib/utils/status-labels';
import { mount } from '@/testing/mount';
import { AT_PROJECT, OnTimeline } from '@/testing/on-timeline';
import { work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const JOB = '00000000-0000-4000-8000-0000000000b2';

test('A job held behind the one before it is its title on the line, under way, opening its session log, which says what it waits for; its turn come, it runs', async () => {
  const drawn = (state: ReturnType<typeof work>) => (
    <OnTimeline>
      <JobButton job={{ id: JOB, title: 'Deciding what is next', work: state }} onRetry={writes().retry} />
    </OnTimeline>
  );
  const held = work({ state: 'held', held_reason: 'queue', environment: null, started_at: null, pilots_own: true });
  const screen = await mount(drawn(held));
  const job = screen.getByTestId('timeline.job');
  await expect.element(job).toHaveTextContent('Deciding what is next');
  await expect.element(job).toHaveAttribute('data-state', 'held');
  await expect.element(screen.getByTestId('timeline.job.pulse')).toBeVisible();
  expect(screen.getByTestId('timeline.job.retry').query()).toBeNull();
  expect(heldReasonLabel(held.held_reason!, held.held_running)).toBe('Waiting for the job before it');
  await job.click();
  await expect.element(screen.getByTestId('address')).toHaveTextContent(`${AT_PROJECT}/sessions/${JOB}`);

  await screen.rerender(drawn(work({ pilots_own: true })));
  await expect.element(job).toHaveAttribute('data-state', 'running');
  await expect.element(job).toHaveTextContent('Deciding what is next');
});
