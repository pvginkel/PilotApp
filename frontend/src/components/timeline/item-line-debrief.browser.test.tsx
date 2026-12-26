/**
 * The Debrief on a done work item's line (F26.6): an icon, its name its tooltip, a link to the item's
 * debrief under its session log's address, where the item's stage session gave one, and nothing of the
 * debrief itself beside it. Where it stands on the line is item.browser.test.tsx's, and that it comes at
 * the turn's end tests/work/session-log/scroll-and-popover.spec.ts's.
 */

import { expect, test } from 'vitest';
import { lineOf, surveyed } from '@/testing/item-line';
import { AT_PROJECT } from '@/testing/on-timeline';

test('is an icon named Debrief that links to the item’s debrief, the line saying nothing of it; none where the session gave no debrief', async () => {
  const run = surveyed({ debriefed: true });
  const { redraw, debrief, said } = await lineOf(run);
  await expect.element(debrief).toHaveTextContent('');
  await expect.element(debrief).toHaveAttribute('title', 'Debrief');
  await expect.element(debrief).toHaveAccessibleName('Debrief');
  await expect.element(debrief).toHaveAttribute('href', `${AT_PROJECT}/sessions/${run.id}/debrief`);
  await expect.element(debrief.css('svg.lucide-notebook-pen')).toBeVisible();
  expect(said.query()).toBeNull();

  await redraw(surveyed());
  expect(debrief.query()).toBeNull();
});
