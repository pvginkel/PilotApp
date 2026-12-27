/**
 * The setup, Pilot's first job in a project (F59.1, F26.3): a work item of his own, which has its
 * line and its session log as a worker's has, and never an env chip, a Stop or a Resume; its turn
 * ended, a quiet done line, whose title and Open go to its session log. That Create places it and
 * that it goes on live is tests/projects/create-project.spec.ts's, its Retry work-retry.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOfItem } from '@/testing/item-box';
import { AT_PROJECT } from '@/testing/on-timeline';
import { done, item, work } from '@/testing/timeline';

const SETUP = 'Setting up the project';
const ID = '00000000-0000-4000-8000-0000000000b1';
/** Its environment is the store's, once its start took it. */
const STORE = { id: 'env-store', name: 'pilot-projects-1' };

async function setupOf(which: Partial<TimelineItem>) {
  const { screen, ...box } = await boxOfItem(item({ id: ID, kind: 'work', form: 'work', title: SETUP, ...which }));
  const part = (name: string) => box.root.getByTestId(`timeline.${name}`);
  return { ...box, part, address: screen.getByTestId('address') };
}

test('is a work item of Pilot’s own while it runs: its title, its line and its session log, no env chip, no Stop or Resume and no row under its line', async () => {
  const { head, title, part, address } = await setupOf({ work: work({ pilots_own: true, setup: true, environment: STORE }) });

  await expect.element(title).toHaveTextContent(SETUP);
  await expect.element(part('work.running')).toBeVisible();
  await expect.element(part('work.line')).toBeVisible();
  for (const none of ['work.environment', 'work.stop', 'work.resume', 'work.retry', 'work.row']) expect(part(none).query()).toBeNull();
  const log = head.getByTestId('timeline.work.session-log');
  await expect.element(log).toHaveAccessibleName('Session log');
  await log.click();
  await expect.element(address).toHaveTextContent(`${AT_PROJECT}/sessions/${ID}`);
});

test('is a quiet done line once its turn ended, Open going to its session log', async () => {
  const { root, part, address } = await setupOf({
    work: work({ state: 'idle', pilots_own: true, setup: true, environment: STORE }),
    done: done({ cause: 'turn_ended' }),
  });

  await expect.element(root).toHaveAttribute('data-state', 'done');
  await expect.element(root).toHaveClass('quiet');
  await expect.element(part('line.title')).toHaveTextContent(SETUP);
  await part('line').hover();
  await part('line.open').click();
  await expect.element(address).toHaveTextContent(`${AT_PROJECT}/sessions/${ID}`);
});
