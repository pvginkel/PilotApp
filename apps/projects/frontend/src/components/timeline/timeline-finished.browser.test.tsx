/** A finished project's timeline (F5.3): its end, "Finished · <stamp>", the archive question under it (F5.6), and no urgent banner (F10.2). */

import { expect, test } from 'vitest';
import type { TimelineItem } from '@/hooks/use-timeline';
import { feedOf } from '@/testing/feed';
import { ADA } from '@/testing/on-timeline';
import { block, done, item, option, prose, timeline } from '@/testing/timeline';

const FINISHED_AT = '2026-10-20T10:00:00Z';
const opening = item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Let us go camping.' });
const question = item({ id: 'question', kind: 'archive_question', title: 'Archive the project?', body: [{ type: 'block', block: block({ options: [option('Archive'), option('Keep')] }) }] });
/** What Finish closed. */
const closed = done({ at: FINISHED_AT, cause: 'finished', by: ADA });
const ask = (id: string, title: string, over: Partial<TimelineItem> = {}) =>
  item({ id, kind: 'question', title, body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question' }) }], ...over });
const finished = (items: TimelineItem[]) => feedOf({ data: timeline(items, { finished_at: FINISHED_AT, archive_question: question.id }) });

test('A finished project’s timeline draws every item as a done line, the opening as it was, and ends in “Finished · <stamp>” and its question', async () => {
  const answered = block({ id: 'Q1', kind: 'question', answer: 'North', by: ADA, at: '2026-10-20T09:20:00Z' });
  const placed = [
    ask('lake', 'Which lake?', { body: [{ type: 'block', block: answered }], done: done({ by: ADA }) }),
    item({ id: 'tent', body: [{ type: 'block', block: block({ options: [option('Dome'), option('Tunnel')] }) }], done: closed }),
    item({ id: 'news', kind: 'notice', title: 'News', body: [prose('One.')], done: closed }),
    ask('storm', 'Storm coming?', { urgent: true, done: closed }),
  ];
  const { screen, item: box } = await finished([opening, ...placed, question]);

  for (const { id } of placed) {
    await expect.element(box(id)).toHaveAttribute('data-state', 'done');
    await expect.element(box(id).getByTestId('timeline.line')).toBeVisible();
  }
  await expect.element(screen.getByTestId('timeline.opening.words')).toHaveTextContent('Let us go camping.');
  await expect.element(screen.getByTestId('timeline.banner')).not.toBeInTheDocument();

  const [end, under] = [...screen.css('.feed-inner').element().children].slice(-2);
  expect([end.getAttribute('data-testid'), end.textContent]).toEqual(['timeline.divider.finished', 'Finished · 20 Oct 2026, 12:00']);
  expect([under.getAttribute('data-testid'), under.getAttribute('data-item-id')]).toEqual(['timeline.item', question.id]);
  await expect.element(screen.getByTestId('timeline.divider.finished.time')).toHaveAttribute('title', 'Tuesday, 20 October 2026 at 12:00:00 CEST');
});

test('A finished project’s timeline pins no banner, not even over an urgent item placed after Finish', async () => {
  const { screen, item: box } = await finished([opening, question, ask('storm', 'Storm coming?', { urgent: true })]);

  await expect.element(box('storm')).toHaveAttribute('data-state', 'open');
  await expect.element(box('storm')).toHaveClass('urgent');
  await expect.element(screen.getByTestId('timeline.divider.finished')).toBeVisible();
  await expect.element(screen.getByTestId('timeline.banner')).not.toBeInTheDocument();
});
