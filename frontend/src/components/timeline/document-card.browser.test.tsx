/**
 * A document's card on the timeline (F24.2, F25.1): a document over about 150 words of its own, and
 * every review, with none of its text drawn: its title, its summary (F34), its count chips, the
 * segment bar (F33), or "N min read" where it has no block, Open, and on a review Reviewed (F25.2);
 * *Unsent* in its head while it has an answer and no Done (D026), Pilot's dots at its end while
 * Pilot writes it (F35), then *Edited <time>* in its head (F28.7). What is a card and what it counts
 * are document-state.test.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { DEFERRED, type BodyPart, type TimelineItem } from '@/hooks/use-timeline';
import { textsOf } from '@/testing/boxes';
import { classesIn, documentIn, inline, PITCH, section, TENT, VAN } from '@/testing/document';
import { boxOfItem } from '@/testing/item-box';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { ADA, AT_PROJECT, BEN, OnTimeline } from '@/testing/on-timeline';
import { block, done, item, option, PILOT, prose } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const AT = '2026-10-20T09:00:00Z';
const SUMMARY = 'Where we go, what we take and who drives.';
const FILLER = prose(Array.from({ length: 160 }, (_, index) => `word${index}`).join(' '));
const STOVE = block({ id: 'D2', options: [option('Gas'), option('Wood')] });
const BIKES = block({ id: 'D3', options: [option('Two'), option('Four')], answer: DEFERRED, deferral: { to: 'plan', title: null }, by: PILOT, at: AT });

/** A document past the inline line. */
const long = (body: BodyPart[], over: Partial<TimelineItem> = {}) =>
  inline({ title: 'The long trip', summary: SUMMARY, body: [FILLER, ...body], word_count: 182, ...over });
/** One that asks five things, the last deferred by Pilot. */
const longTrip = (tent = TENT, over: Partial<TimelineItem> = {}) =>
  long(
    [
      ...section('Which tent?', tent),
      ...section('Which stove?', STOVE),
      ...section('Where do we pitch?', PITCH),
      ...section('Book the van', VAN),
      ...section('How many bikes?', BIKES),
    ],
    over,
  );
const COUNTS = ['2 decisions', '1 question', '1 action', '1 deferred'];

/** A card's own parts, in its item's box. */
const cardIn = (root: Locator) => ({
  root: root.getByTestId('timeline.item.card'),
  summary: root.getByTestId('timeline.item.summary'),
  counts: root.getByTestId('timeline.item.count'),
  readTime: root.getByTestId('timeline.item.read-time'),
  open: root.getByTestId('timeline.item.open'),
  reviewed: root.getByTestId('timeline.item.reviewed'),
});

/** How far a chip's words, and not its icon, stand above its pill's middle, and the pill's height. */
function lift(chip: Element): { lift: number; height: number } {
  const texts = [...chip.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE);
  const words = document.createRange();
  words.setStartBefore(texts[0]);
  words.setEndAfter(texts[texts.length - 1]);
  const [text, pill] = [words.getBoundingClientRect(), chip.getBoundingClientRect()];
  return { lift: (pill.top + pill.bottom) / 2 - (text.top + text.bottom) / 2, height: pill.height };
}

describe('A larger document', () => {
  test('leaves a card: its title, its summary, its count chips, the segment bar and Open, and none of its text', async () => {
    const { root, kind, title } = await boxOfItem(longTrip());
    const card = cardIn(root);
    const { text, blocks, segments, segment, send, unsent } = documentIn(root);

    await expect.element(kind).toHaveTextContent('Document · 5');
    await expect.element(card.root).toBeVisible();
    await expect.element(title).toHaveTextContent('The long trip');
    await expect.element(card.summary).toHaveTextContent(SUMMARY);
    // The deferral counts apart from the decisions still the person's, and makes no Unsent.
    expect(textsOf(card.counts)).toEqual(COUNTS);
    await expect.element(segments).toHaveLength(5);
    await expect.element(segment('D3')).toHaveClass('done');
    await expect.element(segment('D1')).not.toHaveClass('done');
    await expect.element(segment('D1')).toHaveAttribute('title', 'Which tent? · open');
    await expect.element(card.open).toHaveTextContent('Open');
    await expect.element(card.open).toHaveAttribute('href', `${AT_PROJECT}/documents/${longTrip().id}`);

    for (const absent of [card.readTime, card.reviewed, unsent, text, root.getByTestId('timeline.item.text'), blocks, send]) expect(absent.query()).toBeNull();
    expect(classesIn(root.css('.item-body'))).toEqual(['item-head', 'doc-card']);
  });

  test('reads Unsent once it has an answer, a person’s or Pilot’s, its button Open still, its counts as they were', async () => {
    const { root, redraw } = await boxOfItem(longTrip());
    const card = cardIn(root);
    const { segment, unsent } = documentIn(root);
    await expect.element(card.open).toHaveTextContent('Open');

    await redraw(longTrip({ ...TENT, answer: 'Dome', by: ADA, at: AT }));
    await expect.element(unsent).toHaveTextContent('Unsent');
    await expect.element(card.open).toHaveTextContent('Open');
    await expect.element(segment('D1')).toHaveClass('done');
    expect(textsOf(card.counts)).toEqual(COUNTS);

    // Pilot's answer counts apart from what is still the person's, and is an answer to send.
    await redraw(long([...section('Which tent?', TENT), ...section('Where do we pitch?', { ...PITCH, answer: 'Lake Garda', by: PILOT, at: AT })]));
    expect(textsOf(card.counts)).toEqual(['1 decision', '1 settled by Pilot']);
    await expect.element(unsent).toHaveTextContent('Unsent');
    await expect.element(card.open).toHaveTextContent('Open');
  });

  // The Draft chip's stand so too, against the same chip: tests/projects/project-head/project-head.spec.ts.
  test.each([
    { on: 'a wide window', width: 1280, height: 720 },
    { on: 'a phone', width: 390, height: 844 },
  ])('its count chips’ words stand a pixel higher in their pills than a shared chip’s on $on, the pills as high', async ({ width, height }) => {
    await page.viewport(width, height);
    const screen = await mount(
      <OnTimeline>
        {drawn(longTrip())}
        {drawn(item({ id: 'for-ben', kind: 'notice', title: 'For Ben', body: [prose('A note for Ben.')], for_user: BEN }))}
      </OnTimeline>,
    );
    const shared = lift(screen.getByTestId('timeline.item.for').element());
    const { counts } = cardIn(screen.css('[data-kind="document"]'));
    expect(textsOf(counts)).toEqual(COUNTS);
    for (const count of counts.elements().map(lift)) {
      expect(count.lift - shared.lift).toBeCloseTo(1, 1);
      expect(count.height).toBeCloseTo(shared.height, 1);
    }
  });

  test('with no block reads “N min read” in place of the bar', async () => {
    const { root } = await boxOfItem(long([], { title: 'Packing notes', summary: null, word_count: 600, read_minutes: 3 }));
    const card = cardIn(root);
    await expect.element(card.readTime).toHaveTextContent('3 min read');
    await expect.element(card.open).toHaveTextContent('Open');
    expect(documentIn(root).segments.query()).toBeNull();
    expect(card.counts.query()).toBeNull();
  });

  test('ends in Pilot’s dots while Pilot writes it, and once the turn ended, Edited <time> stands in its head', async () => {
    const { root, redraw } = await boxOfItem(longTrip(TENT, { writing: true }));
    const { writing, edited } = documentIn(root);
    await expect.element(writing).toBeVisible();
    expect(classesIn(root.css('.item-body'))).toEqual(['item-head', 'doc-card', 'typing']);
    expect(edited.query()).toBeNull();

    await redraw(longTrip(TENT, { edited_at: '2026-10-20T09:20:00Z' }));
    expect(writing.query()).toBeNull();
    await expect.element(edited).toHaveTextContent('Edited 11:20');
    await expect.element(edited.css('.avatar')).toHaveAttribute('title', 'Pilot');
  });
});

describe('A review', () => {
  const plan = item({ kind: 'review', title: 'The plan', summary: SUMMARY, body: [prose('Read the plan through.')], word_count: 4, read_minutes: 1 });

  test('is a card however short: its title, its summary, “N min read”, Open and Reviewed, which makes it its done line', async () => {
    const reviewed = vi.fn(() => Promise.resolve());
    const { root, kind, title, redraw } = await boxOfItem(plan, { writes: writes({ reviewed }) });
    const card = cardIn(root);

    await expect.element(kind).toHaveTextContent('Review');
    await expect.element(title).toHaveTextContent('The plan');
    await expect.element(card.summary).toHaveTextContent(SUMMARY);
    await expect.element(card.readTime).toHaveTextContent('1 min read');
    await expect.element(card.open).toHaveTextContent('Open');
    for (const absent of [card.counts, documentIn(root).segments, documentIn(root).unsent, root.getByTestId('timeline.item.text')]) expect(absent.query()).toBeNull();

    await card.reviewed.click();
    expect(reviewed.mock.calls).toEqual([[plan.id]]);
    await redraw({ ...plan, done: done({ cause: 'marked', by: ADA }) });
    await expect.element(root).toHaveAttribute('data-state', 'done');
    await expect.element(root.getByTestId('timeline.line.title')).toHaveTextContent('The plan');
  });

  test('of many words says how long it reads, and has no summary where its text gives none', async () => {
    const { root } = await boxOfItem({ ...plan, title: 'The long plan', summary: null, body: [FILLER], word_count: 600, read_minutes: 3 });
    const card = cardIn(root);
    await expect.element(card.readTime).toHaveTextContent('3 min read');
    expect(card.summary.query()).toBeNull();
  });
});
