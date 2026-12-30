/**
 * The archive question (F5.6): under a finished project's end, its Archive and Keep, each chosen
 * first and then sent, as in every one-ask item (F32.3), its done line staying there with no Undo;
 * and opened at its address, the two in its block's place. That it is placed is
 * backend/tests/services/timeline/test_timeline_service_work.py's, and what Archive does
 * tests/timeline/archive-question.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import type { Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { boxOf } from 'pilot-ui/testing/boxes';
import { feedOf } from '@/testing/feed';
import { ADA } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { documentOf, sheetOf } from '@/testing/sheet';
import { block, done, item, option, prose, timeline } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

/** The question of a finish, open, of an id of its own, whose choice no other test's shows. */
const question = (name: string, answer: string | null = null): TimelineItem =>
  item({
    id: own(name),
    kind: 'archive_question',
    title: 'Archive the project?',
    body: [{ type: 'block', block: block({ options: [option('Archive'), option('Keep')], ...(answer !== null && { answer, by: ADA, at: '2026-10-20T10:20:00Z' }) }) }],
    ...(answer !== null && { done: done({ by: ADA, at: '2026-10-20T10:20:00Z' }) }),
  });
/** The timeline of a project finished with it, a notice of before the finish over it. */
const finished = (asked: TimelineItem) => {
  const news = item({ id: 'news', kind: 'notice', title: 'News', body: [prose('The site opens in May.')], done: done({ cause: 'finished', by: ADA }) });
  return timeline([news, asked], { finished_at: '2026-10-20T10:00:00Z', archive_question: asked.id });
};
const taken = () => vi.fn<TimelineWrites['answer']>(() => Promise.resolve(kept()));

const controlsIn = (root: Locator) => {
  const part = (name: string) => root.getByTestId(`timeline.archive-question.${name}`);
  return { archive: part('archive'), keep: part('keep'), send: part('send') };
};

/** The feed's last two rows, by their test ids. */
const lastRows = (feed: Locator) => [...feed.css('.feed-inner').element().children].slice(-2).map((row) => row.getAttribute('data-testid'));

test('stands under the end divider after a finish, with Archive and Keep, plain buttons, and Send waiting at their row’s end', async () => {
  const asked = question('placed');
  const { root, item: box } = await feedOf({ data: finished(asked) });
  const at = box(asked.id);
  const { archive, keep, send } = controlsIn(at);

  await expect.element(at).toHaveAttribute('data-kind', 'archive_question');
  await expect.element(at).toHaveAttribute('data-state', 'open');
  await expect.element(at.getByTestId('timeline.item.title')).toHaveTextContent('Archive the project?');
  await expect.element(archive).toHaveTextContent('Archive');
  await expect.element(keep).toHaveTextContent('Keep');
  await expect.element(archive).toHaveClass('btn', { exact: true });
  await expect.element(keep).toHaveClass('btn', { exact: true });
  await expect.element(send).toHaveTextContent('Send');
  await expect.element(send.css('svg')).toHaveClass('lucide-send');
  await expect.element(send).toBeDisabled();
  const [sendAt, keepAt, row] = [send, keep, at.css('.item-actions')].map(boxOf);
  expect(sendAt.top).toBeCloseTo(keepAt.top, 0);
  expect(sendAt.right).toBeCloseTo(row.right, 0);
  expect(lastRows(root)).toEqual(['timeline.divider.finished', 'timeline.item']);
});

test('Keep, chosen and then sent, closes it, its done line staying under the divider with no Undo', async () => {
  const answer = taken();
  const asked = question('kept');
  const first = await feedOf({ data: finished(asked) });
  const { archive, keep } = controlsIn(first.item(asked.id));

  // A press only chooses, and another moves the choice: a write here fails the test.
  await archive.click();
  await expect.element(archive).toHaveClass('btn btn-soft', { exact: true });
  await keep.click();
  await expect.element(keep).toHaveClass('btn btn-soft', { exact: true });
  await expect.element(archive).toHaveClass('btn', { exact: true });
  await expect.element(first.item(asked.id)).toHaveAttribute('data-state', 'open');

  // The choice stands drawn again.
  await first.screen.unmount();
  const { root, item: box, redraw } = await feedOf({ data: finished(asked), writes: writes({ answer }) });
  const at = box(asked.id);
  await expect.element(controlsIn(at).keep).toHaveAttribute('data-chosen', 'true');
  await controlsIn(at).send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Keep', note: undefined }]]);

  await redraw({ data: finished(question('kept', 'Keep')) });
  await expect.element(at).toHaveAttribute('data-state', 'done');
  await expect.element(at.getByTestId('timeline.line.title')).toHaveTextContent('Archive the project?');
  await expect.element(at.getByTestId('timeline.line.said')).toHaveTextContent('Keep');
  await expect.element(at.getByTestId('timeline.line.undo')).not.toBeInTheDocument();
  expect(lastRows(root)).toEqual(['timeline.divider.finished', 'timeline.item']);
});

test('opened at its address, it stands as Archive and Keep in its block’s place, with no words to type', async () => {
  const answer = taken();
  const asked = question('opened');
  const { screen, root, title, redraw } = await sheetOf({ data: documentOf(asked), writes: writes({ answer }) });
  const { archive, keep, send } = controlsIn(root);
  const blocks = root.getByTestId('timeline.block');

  await expect.element(title).toHaveTextContent('Archive the project?');
  await expect.element(archive).toHaveTextContent('Archive');
  await expect.element(keep).toHaveTextContent('Keep');
  await expect.element(blocks).not.toBeInTheDocument();

  await expect.element(send).toBeDisabled();
  await keep.click();
  await expect.element(screen.getByTestId('overlay.done-chip')).not.toBeInTheDocument();
  expect(answer).not.toHaveBeenCalled();
  await send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Keep', note: undefined }]]);

  await redraw({ data: documentOf(question('opened', 'Keep')) });
  await expect.element(screen.getByTestId('overlay.done')).toBeVisible();
  await expect.element(keep).not.toBeInTheDocument();
  await expect.element(blocks).toHaveLength(1);
});
