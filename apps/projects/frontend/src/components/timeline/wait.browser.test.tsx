/**
 * A wait on the timeline (F27), as its item draws it. A card wait open has its kind's ticket and
 * *Wait*, its cards as ticket links, the states it waits for and since when it waits, and its firings,
 * a line each with what Pilot did with it where it did anything (F27.1); a timed wait its hourglass
 * and its due time from now, and what Pilot did once that fired it (F27.2). The head's one button,
 * touching Discuss on its left, is an icon with the job's mark under the mouse (F59.3), its label its
 * tooltip, *Check now* or *Skip wait*: a press records the person's request, and while Pilot is
 * checking it is disabled, the reason its tooltip (F27.3). Closed, it is its line, its title, its
 * time and the note Pilot closed it with, with nothing behind it (F27.4). A due time's words are
 * src/lib/utils/time-format.test.ts's, that it is counted by the wall clock
 * src/hooks/use-now.browser.test.tsx's, a closed one's menu on a phone item-line-phone.touch.test.tsx's,
 * and a firing and a request that arrive live tests/timeline/waits.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import type { TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { linker } from '@/lib/links';
import { formatTime } from '@/lib/utils/time-format';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { boxOfItem } from '@/testing/item-box';
import { lineOf } from '@/testing/item-line';
import { ADA } from '@/testing/on-timeline';
import { done, item } from '@/testing/timeline';
import { writes } from '@/testing/writes';

type Wait = NonNullable<TimelineItem['wait']>;
type Firing = Wait['firings'][number];

const MINUTE = 60_000;
const [HOUR, DAY] = [60 * MINUTE, 24 * 60 * MINUTE];
/** When each is drawn: on the day it was placed, an hour later, 12:00 in Amsterdam. */
const NOW = Date.parse('2026-10-20T10:00:00Z');
const at = (span: number) => new Date(NOW + span).toISOString();
const FIRED = '2026-10-20T09:30:00Z';
const NOTE = 'The card read Done at 09:40; the rollout goes on';
const link = linker({ ticket_id_pattern: '[A-Z]+-\\d+', ticket_url_template: 'https://tracker.example.com/issue/{id}', environment_link_base_url: null, environments: [] });

const CHECKING = { open: false, refusal: 'Pilot is checking' };
const firing = (over: Partial<Firing>): Firing => ({ seq: 1, cause: 'due', fired_at: FIRED, outcome: null, requested_by: null, transition: null, ...over });
const moved = (outcome: Firing['outcome']) =>
  firing({ cause: 'transition', transition: { at: FIRED, by: 'ada', card: 'PL-4', from_state: 'In Progress', to_state: 'Done' }, outcome });
const requested = (outcome: Firing['outcome']) => firing({ cause: 'requested', requested_by: ADA, outcome });

/** A card wait on two cards, and a timed wait three hours from its due time. */
const onCards = (over: Partial<Wait> = {}, how: Partial<TimelineItem> = {}) =>
  item({
    kind: 'card_wait',
    form: 'wait',
    title: 'The night shift takes the cards',
    wait: { cards: ['PL-1', 'PL-4'], states: ['Done', "Won't fix"], due_at: null, firings: [], note: null, request: { label: 'Check now', open: true, refusal: null }, ...over },
    ...how,
  });
const timed = (over: Partial<Wait> = {}, how: Partial<TimelineItem> = {}) =>
  item({
    kind: 'timed_wait',
    form: 'wait',
    title: 'The certificate is issued',
    wait: { cards: null, states: null, due_at: at(3 * HOUR), firings: [], note: null, request: { label: 'Skip wait', open: true, refusal: null }, ...over },
    ...how,
  });

/** The wait open, by its parts, as it stands at `NOW`. */
async function opened(which: TimelineItem, request: TimelineWrites['request'] = writes().request) {
  stopClock(NOW);
  const { root, kind, title, redraw } = await boxOfItem(which, { writes: writes({ request }) }, { link });
  const part = (name: string) => root.getByTestId(`timeline.wait.${name}`);
  return {
    root,
    kind,
    title,
    redraw,
    link: root.getByTestId('timeline.item.link'),
    discuss: root.getByTestId('timeline.item.discuss'),
    on: part('on'),
    cards: part('card').getByRole('link'),
    since: part('since'),
    due: part('due'),
    firings: part('firing'),
    outcome: part('outcome'),
    request: part('request'),
  };
}

describe('A card wait', () => {
  test('shows its cards as ticket links, the states it waits for and since when; a firing’s line has its card a ticket link, its time and Pilot’s turn, Pilot checking, then left open', async () => {
    const wait = await opened(onCards());

    await expect.element(wait.root).toHaveAttribute('data-state', 'open');
    await expect.element(wait.root).toHaveAttribute('data-kind', 'card_wait');
    await expect.element(wait.kind).toHaveTextContent('Wait');
    await expect.element(wait.kind.css('svg')).toHaveClass('lucide-ticket');
    await expect.element(wait.title).toHaveTextContent('The night shift takes the cards');
    await expect.element(wait.on).toHaveTextContent("PL-1, PL-4 → Done or Won't fix");
    await expect.element(wait.cards).toHaveLength(2);
    expect(textsOf(wait.cards)).toEqual(['PL-1', 'PL-4']);
    await expect.element(wait.cards.last()).toHaveAttribute('href', 'https://tracker.example.com/issue/PL-4');
    await expect.element(wait.since).toHaveTextContent('Waiting since 11:00');
    await expect.element(wait.since.css('time')).toHaveAttribute('title', formatTime('2026-10-20T09:00:00Z', 'full'));
    expect(wait.firings.query()).toBeNull();
    await expect.element(wait.request).toBeEnabled();

    await wait.redraw(onCards({ firings: [moved('pilots_turn')], request: { label: 'Check now', ...CHECKING } }));
    await expect.element(wait.firings).toHaveTextContent('PL-4 → Done · 11:30 · Pilot’s turn');
    await expect.element(wait.firings.getByRole('link')).toHaveAttribute('href', 'https://tracker.example.com/issue/PL-4');
    await expect.element(wait.firings.css('time')).toHaveAttribute('title', formatTime(FIRED, 'full'));
    await expect.element(wait.request).toBeDisabled();
    await expect.element(wait.request).toHaveAttribute('title', 'Pilot is checking');

    await wait.redraw(onCards({ firings: [moved('left_open')] }));
    await expect.element(wait.firings).toHaveTextContent('PL-4 → Done · 11:30 · left open');
    await expect.element(wait.request).toBeEnabled();
    await expect.element(wait.request).toHaveAttribute('title', 'Check now');
  });

  test('ends a firing’s line at its time where Pilot did nothing with it', async () => {
    const wait = await opened(onCards({ firings: [moved(null)] }));
    await expect.element(wait.firings).toHaveTextContent('PL-4 → Done · 11:30');
    expect(wait.outcome.query()).toBeNull();
  });
});

describe('The request’s button', () => {
  test('is an icon in the head touching Discuss on its left, its label its tooltip, Check now on a card wait, the job’s mark in the hourglass’s place under the mouse', async () => {
    const wait = await opened(onCards());
    const [mark, hourglass] = [wait.request.css('.job-glyph'), wait.request.css('svg:not(.job-glyph)')];

    await expect.element(wait.request).toHaveAttribute('title', 'Check now');
    await expect.element(wait.request).toHaveAttribute('aria-label', 'Check now');
    await expect.element(wait.request).toHaveTextContent('');
    await expect.element(hourglass.css('path')).toHaveLength(6);
    await expect.element(mark).not.toBeVisible();
    await wait.request.hover();
    await expect.element(mark).toBeVisible();
    await expect.element(hourglass).not.toBeVisible();
    for (const [left, right] of [[wait.link, wait.discuss], [wait.discuss, wait.request]] as const) {
      expect(Math.abs(boxOf(left).right - boxOf(right).left)).toBeLessThan(1);
    }
  });

  test('is Skip wait on a timed wait, whose press records the request, its line beside the due time', async () => {
    const onRequest = vi.fn<TimelineWrites['request']>(() => Promise.resolve());
    const which = timed();
    const wait = await opened(which, onRequest);

    await expect.element(wait.request).toHaveAttribute('title', 'Skip wait');
    await expect.element(wait.request).toHaveAttribute('aria-label', 'Skip wait');
    await wait.request.click();
    expect(onRequest.mock.calls).toEqual([[which.id]]);

    await wait.redraw(timed({ firings: [requested('pilots_turn')], request: { label: 'Skip wait', ...CHECKING } }));
    await expect.element(wait.firings).toHaveTextContent('Skip requested by ada · 11:30 · Pilot’s turn');
    await expect.element(wait.due).toHaveTextContent('Due in 3 hours');
    await expect.element(wait.request).toBeDisabled();
    await expect.element(wait.request).toHaveAttribute('title', 'Pilot is checking');
  });
});

describe('A timed wait', () => {
  test('shows its hourglass and its due time from now, its full stamp the tooltip, and no cards, no since and no firing', async () => {
    const due = at(3 * DAY + HOUR);
    const wait = await opened(timed({ due_at: due }));

    await expect.element(wait.root).toHaveAttribute('data-kind', 'timed_wait');
    await expect.element(wait.kind).toHaveTextContent('Wait');
    await expect.element(wait.kind.css('svg')).toHaveClass('lucide-hourglass');
    await expect.element(wait.due).toHaveTextContent('Due in 3 days');
    await expect.element(wait.due.css('time')).toHaveAttribute('title', formatTime(due, 'full'));
    for (const none of [wait.on, wait.since, wait.firings]) expect(none.query()).toBeNull();
  });

  test('past its due time and fired, reads how long ago it was due and that it is Pilot’s turn', async () => {
    const wait = await opened(
      timed({ due_at: at(-5 * MINUTE + 10_000), firings: [firing({ outcome: 'pilots_turn' })], request: { label: 'Skip wait', ...CHECKING } }),
    );

    await expect.element(wait.due).toHaveTextContent('Due 5 minutes ago · Pilot’s turn');
    expect(wait.firings.query()).toBeNull();
    await expect.element(wait.request).toBeDisabled();
    await expect.element(wait.request).toHaveAttribute('title', 'Pilot is checking');
  });
});

describe('A wait done', () => {
  const CLOSED = { open: false, refusal: 'it is done' };

  test('by Pilot is its line: its title, the time and the note, with Discuss and no Open, Undo or request, its title opening nothing', async () => {
    const line = await lineOf(onCards({ note: NOTE, request: { label: 'Check now', ...CLOSED } }, { done: done({ cause: 'marked' }) }));

    await expect.element(line.root).toHaveAttribute('data-state', 'done');
    await expect.element(line.title).toHaveTextContent('The night shift takes the cards');
    await expect.element(line.time).toHaveTextContent('11:20');
    await expect.element(line.root.getByTestId('timeline.line.wait-note')).toHaveTextContent(NOTE);
    await line.line.hover();
    await expect.element(line.discuss).toBeVisible();
    for (const none of [line.open, line.undo, line.root.getByTestId('timeline.wait.request')]) expect(none.query()).toBeNull();
    await line.title.click();
    await expect.element(line.address).toHaveTextContent('/');
  });

  test('by Finish has no note and no Undo', async () => {
    const line = await lineOf(timed({ request: { label: 'Skip wait', ...CLOSED } }, { done: done({ cause: 'finished', by: ADA }) }));

    await expect.element(line.root).toHaveAttribute('data-state', 'done');
    await expect.element(line.title).toHaveTextContent('The certificate is issued');
    for (const none of [line.root.getByTestId('timeline.line.wait-note'), line.undo]) expect(none.query()).toBeNull();
  });
});
