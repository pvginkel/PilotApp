/**
 * The block heads and item heads of a phone, on the whole item (F98.3): on a narrow window a block
 * head wraps what does not fit, and Answered keeps its icon alone; an item's head keeps to its card,
 * Urgent its triangle and *Edited* a pencil, their words kept for a screen reader, and the page
 * scrolls no wider than itself; on the narrowest an item's head, a work item's with its Session log
 * and Stop icons too, wraps rather than leave its card, Discuss staying at the end of its first row.
 * A wide window keeps every word. Each part of an item's head by itself is
 * item-head.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { inline, section } from '@/testing/document';
import { feedOf } from '@/testing/feed';
import { boxOfItem } from '@/testing/item-box';
import { block, item, option, PILOT, prose, timeline, work } from '@/testing/timeline';

/** A phone's zoom until a size is picked, 107 % (pilot-ui's size.ts): a length of the page's in the window's pixels. */
const PHONE_ZOOM = 32 / 30;

/** An open decision Pilot answered. */
const PILOTS = item({
  body: [
    prose('Which tent for the trip?'),
    {
      type: 'block',
      block: block({
        options: [option('Dome', { text: 'up in five minutes, and light enough to carry on the bike' }), option('Tunnel')],
        answer: 'Tunnel',
        by: PILOT,
        at: '2026-10-20T09:00:00Z',
      }),
    },
  ],
});

const TRIP = inline({
  id: 'trip',
  urgent: true,
  edited_at: '2026-10-20T09:20:00Z',
  body: [
    ...section('Which tent?', block({ options: [option('Dome'), option('Tunnel')] })),
    ...section('Where do we pitch?', block({ id: 'Q1', kind: 'question' })),
    prose('We pack light.', 'Q1'),
  ],
});
const SURVEY = item({ id: 'survey', kind: 'work', form: 'work', title: 'Survey the campsites', work: work() });

/** The timeline with an urgent document of two asks that Pilot edited, and a work item that has just begun to run. */
async function crowded() {
  stopClock('2026-10-20T09:00:10Z');
  const { root: feed, item: box } = await feedOf({ data: timeline([TRIP, SURVEY]) });
  const partsOf = (id: string) => {
    const root = box(id);
    const part = (name: string) => root.getByTestId(`timeline.${name}`);
    return {
      root,
      head: part('item.head'),
      kind: part('item.kind'),
      urgent: part('item.urgent'),
      edited: part('item.edited'),
      discuss: part('item.discuss'),
      running: part('work.running'),
      sessionLog: part('work.session-log'),
      stop: part('work.stop'),
    };
  };
  return { feed, trip: partsOf(TRIP.id), survey: partsOf(SURVEY.id) };
}

/** How much wider than itself a box scrolls. */
const overflowOf = (box: Locator) => box.element().scrollWidth - box.element().clientWidth;
const partsIn = (head: Locator) => [...head.element().children].map((part) => part.getBoundingClientRect());

/** None of the head's parts stands past the card's edge. */
function expectInside(card: Locator, head: Locator) {
  expect(Math.max(...partsIn(head).map(({ right }) => right))).toBeLessThanOrEqual(boxOf(card).right);
  expect(overflowOf(head)).toBeLessThanOrEqual(0);
}

test('on a phone a block head shows Answered as its icon, its word kept for a screen reader', async () => {
  await page.viewport(390, 844);
  const { block: at } = await boxOfItem(PILOTS);
  await expect.element(at.answered).toBeVisible();
  await expect.element(at.answered.css('.icon')).toBeVisible();
  await expect.element(at.answered).toHaveTextContent('Answered');
  const word = boxOf(at.answered.css('.chip-label'));
  expect(word.width).toBeLessThanOrEqual(PHONE_ZOOM);
  expect(word.height).toBeLessThanOrEqual(PHONE_ZOOM);
});

test('on a wide window Answered keeps its word', async () => {
  const { block: at } = await boxOfItem(PILOTS);
  const word = at.answered.css('.chip-label');
  await expect.element(word).toBeVisible();
  expect(boxOf(word).width).toBeGreaterThan(30);
});

test('on a phone an item’s head keeps to its card, a work item’s on one line, Urgent its triangle and Edited a pencil, and the page scrolls no wider than itself', async () => {
  await page.viewport(390, 844);
  const { feed, trip, survey } = await crowded();
  await expect.element(survey.running).toBeVisible();

  await expect.element(trip.kind).toHaveTextContent('Document · 2');
  await expect.element(trip.urgent.css('.icon')).toBeVisible();
  await expect.element(trip.urgent).toHaveTextContent('Urgent');
  expect(boxOf(trip.urgent.css('.chip-label')).width).toBeLessThanOrEqual(PHONE_ZOOM);
  await expect.element(trip.edited.css('.avatar')).toBeVisible();
  await expect.element(trip.edited.css('.edited-icon')).toBeVisible();
  await expect.element(trip.edited).toHaveTextContent('Edited 11:20');
  expect(boxOf(trip.edited.css('.edited-label')).width).toBeLessThanOrEqual(PHONE_ZOOM);

  // The link icon and Discuss at the end of its first line take the room that kept a document's
  // head this crowded on one line (F187.2): its last parts wrap.
  expectInside(trip.root, trip.head);
  expectInside(survey.root, survey.head);
  const middles = partsIn(survey.head)
    .filter(({ width }) => width > 1)
    .map(({ top, height }) => top + height / 2);
  expect(Math.max(...middles) - Math.min(...middles)).toBeLessThan(6);
  expect(overflowOf(feed)).toBe(0);
});

test('on the narrowest phone a block head wraps what does not fit onto a second row', async () => {
  await page.viewport(280, 653);
  const { block: at } = await boxOfItem(PILOTS);
  await expect.element(at.who).toBeVisible();
  expect(boxOf(at.who).top).toBeGreaterThanOrEqual(boxOf(at.kind).bottom - 1);
  expect(overflowOf(at.head)).toBeLessThanOrEqual(0);
});

test('on the narrowest phone an item’s head wraps what does not fit, Discuss staying at the end of its first row, none of it leaving the card', async () => {
  await page.viewport(280, 653);
  const { feed, trip, survey } = await crowded();
  await expect.element(trip.edited).toBeVisible();
  await expect.element(survey.running).toBeVisible();

  for (const { root, head, kind, discuss } of [trip, survey]) {
    const [first, last] = [boxOf(kind), boxOf(discuss)];
    expect(first.height).toBeLessThan(30);
    expect(boxOf(head).height).toBeGreaterThan(2 * first.height - 1);
    expect(Math.abs(last.top + last.height / 2 - (first.top + first.height / 2))).toBeLessThan(2);
    expect(last.right).toBeLessThanOrEqual(boxOf(root).right);
    expect(overflowOf(head)).toBeLessThanOrEqual(0);
  }
  // A running work item's head has Session log's and Stop's icons too.
  for (const icon of [survey.sessionLog, survey.stop]) expect(boxOf(icon).right).toBeLessThanOrEqual(boxOf(survey.root).right);
  expect(overflowOf(feed)).toBe(0);
});
