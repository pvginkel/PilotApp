/**
 * The ready box of a project whose setup is done (F48.3), as its timeline draws it: the last thing in
 * it, a box with a border, as wide as what it holds and centred, a small primary Resume with a play
 * left of a muted line, which has the job's mark under the mouse (F59.3); at the end of a timeline
 * shorter than the page, not at the page's foot; gone once the timeline names no setup. How it sticks
 * to the foot of one that scrolls is src/components/shared/ready-box.browser.test.tsx's, and that it
 * comes as the setup's turn ends, and what its Resume lets go, tests/projects/create-project.spec.ts's.
 */

import { expect, test } from 'vitest';
import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { feedOf } from '@/testing/feed';
import { done, item, timeline, work } from '@/testing/timeline';

const SETUP = item({
  id: 'setup',
  kind: 'work',
  form: 'work',
  title: 'Setting up the project',
  work: work({ state: 'idle', pilots_own: true, setup: true, environment: null }),
  done: done({ cause: 'turn_ended' }),
});
/** The work item placed while the setup ran, held by the pause. */
const TENTS = item({ id: 'tents', kind: 'work', form: 'work', title: 'Pitching the tents', seq: 2, work: work({ state: 'held', held_reason: 'paused', environment: null, started_at: null }) });

const READY = timeline([SETUP, TENTS], { ready_after: SETUP.id });

test('stands at the timeline’s end, a box with a border, as wide as what it holds and centred, Resume left of its muted line, the job’s mark on it under the mouse; gone once the timeline names no setup', async () => {
  const { screen, root, redraw, item: at } = await feedOf({ data: READY });
  const [ready, resume, line] = ['timeline.ready', 'timeline.ready.resume', 'timeline.ready.line'].map((testId) => screen.getByTestId(testId));
  const column = screen.css('.feed-inner');

  await expect.element(ready!).toBeVisible();
  expect(column.element().lastElementChild).toBe(ready!.element());
  await expect.element(resume!).toHaveTextContent('Resume');
  await expect.element(resume!).toHaveAttribute('class', 'btn btn-primary btn-sm');
  await expect.element(resume!.css('.lucide-play')).toBeVisible();
  await expect.element(line!).toHaveTextContent('The project is set up and ready to start.');
  expect(getComputedStyle(line!.element()).color).toBe(cssColour('hsl(var(--muted-foreground))'));
  const { borderTopStyle, borderTopWidth, position } = getComputedStyle(ready!.element());
  expect({ borderTopStyle, borderTopWidth, position }).toEqual({ borderTopStyle: 'solid', borderTopWidth: '1px', position: 'sticky' });

  const [box, button, words, inner] = [ready!, resume!, line!, column].map(boxOf);
  expect(Math.abs(box!.left + box!.width / 2 - (inner!.left + inner!.width / 2))).toBeLessThan(1);
  expect(button!.right).toBeLessThanOrEqual(words!.left);
  expect(box!.width).toBeLessThan(words!.right - button!.left + 40);
  // A timeline shorter than the page: the box stands at its end, under the last item, not at the page's foot.
  expect(box!.bottom).toBeLessThan(boxOf(root).bottom - 100);
  expect(box!.top).toBeGreaterThanOrEqual(boxOf(at(TENTS.id)).bottom);

  await resume!.hover();
  await expect.element(resume!.css('.job-glyph')).toBeVisible();
  await expect.element(resume!.css('.lucide-play')).not.toBeVisible();

  await redraw({ data: timeline([SETUP, TENTS]) });
  await expect.element(ready!).not.toBeInTheDocument();
});
