/**
 * A worker's run's session log's head on a phone (F28.10, F69.1), a view: the link icon and Discuss
 * stand in it, the Debrief before them only where the item has one (F26.6), and Pilot's job after its
 * turn, while it runs, takes a row of its own under its title's lines, its dot level with the title,
 * and opens the job's log. Off a phone the job stands before the cross, and that a phone's view is
 * pushed over the one it opens from, Back taking it off, is tests/timeline/jobs.spec.ts's.
 */

import { createRef } from 'react';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { SessionLogSheet } from '@/components/overlay/session-log-sheet';
import { PhoneViewContext } from '@/hooks/use-phone-tab';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { surveyed } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { AT_PROJECT, InProject } from '@/testing/on-timeline';
import { work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const JOB = '00000000-0000-4000-8000-0000000000b1';

/** The session's log's view on a phone, its item done, by the parts of its head. */
async function viewed(which: TimelineItem) {
  await page.viewport(390, 844);
  const screen = await mount(
    <InProject>
      <PhoneViewContext value={{ back: () => undefined, under: null, scroll: 0, keep: () => undefined }}>
        <SessionLogSheet sessionId={which.id} item={which} work={which.work!} failed={false} onRetry={writes().retry} body={createRef()}>
          The turn ended.
        </SessionLogSheet>
      </PhoneViewContext>
    </InProject>,
  );
  const part = (name: string) => screen.getByTestId(`overlay.${name}`);
  return { title: part('title'), sub: part('sub'), job: part('job'), pulse: part('job.pulse'), debrief: part('debrief'), link: part('link'), discuss: part('discuss'), address: screen.getByTestId('address') };
}

test('Pilot’s job after its turn, running, takes a row of its own under the head’s lines, its dot level with the title, and opens its own log', async () => {
  const next = { id: JOB, title: 'Deciding what is next', work: work({ pilots_own: true, environment: null }) };
  const at = await viewed({ ...surveyed(), after_turn: next });

  await expect.element(at.job).toHaveAttribute('data-form', 'running');
  expect(boxOf(at.job).top).toBeGreaterThanOrEqual(boxOf(at.sub).bottom - 1);
  expect(Math.abs(boxOf(at.pulse).left - boxOf(at.title).left)).toBeLessThanOrEqual(1);
  await at.job.click();
  await expect.element(at.address).toHaveTextContent(`${AT_PROJECT}/sessions/${JOB}`);
});

test('has the link icon and Discuss, and no Debrief where its item has none', async () => {
  const at = await viewed(surveyed());

  for (const shown of [at.link, at.discuss]) await expect.element(shown).toBeVisible();
  for (const none of [at.debrief, at.job]) expect(none.query()).toBeNull();
});
