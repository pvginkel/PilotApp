/**
 * A section Pilot settled (F31.5), its answer Pilot's own or a deferral, in its document: one line
 * in the inline document, in its tab and in the done view, consecutive lines one list; the whole
 * section under its head once its line is pressed, a segment of the bar (F33) gone to or the block's
 * address (F97) opened; its line again from its head, the line or the head pressed handing the
 * keyboard focus to the one that replaces it. Which sections stand so is sections.test.ts's, and how
 * a line shares its width settled.browser.test.tsx's; a card's block address, which opens its tab,
 * is tests/timeline/settled.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import { DEFERRED, type BodyPart } from '@/hooks/use-timeline';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { classesIn, documentIn, inline, section, VAN } from '@/testing/document';
import { BLOCK_MARGIN, feedOf } from '@/testing/feed';
import { ADA } from '@/testing/on-timeline';
import { documentOf, sheetOf } from '@/testing/sheet';
import { block, done, item, option, PILOT, prose, timeline } from '@/testing/timeline';

const AT = '2026-10-20T09:00:00Z';
const LONG_NOTE = 'Lake Garda has the shortest drive of the three, a shop at the gate and room for the van. '.repeat(4).trim();
const TENT = block({ options: [option('Dome'), option('Tunnel')], answer: 'Dome', by: PILOT, at: AT, note: 'Rain is forecast.' });
const PITCH = block({ id: 'Q1', kind: 'question', answer: 'Lake Garda', by: PILOT, at: AT, note: LONG_NOTE });
const BIKES = block({
  id: 'D3',
  options: [option('Two'), option('Four')],
  answer: DEFERRED,
  deferral: { to: 'plan', title: null },
  by: PILOT,
  at: AT,
  note: 'Once we know who comes.',
});
/** Two settled sections in a row, the person's own block, and a deferred section. */
const TRIP: BodyPart[] = [
  prose('We leave on Friday.'),
  ...section('Which **tent**?', TENT, 'The forecast says rain all weekend.'),
  ...section('Where do we pitch?', PITCH),
  ...section('Book the van', VAN),
  ...section('How many bikes?', BIKES),
];
const FOLDED = ['prose', 'settled-lines', 'prose', 'block open', 'settled-lines'];

const opening = item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Plan the camping trip.' });
/** The timeline as each read gives it, the trip on it and `after` it. */
const read = (after = 0) =>
  timeline([
    opening,
    inline({ id: 'trip', body: TRIP }),
    ...Array.from({ length: after }, (_, index) => item({ id: `n${index + 1}`, kind: 'notice', title: `Notice ${index + 1}`, body: [prose('A notice.\n\nOf a few lines.')] })),
  ]);

/** The trip inline on its timeline, by its parts. */
async function tripInline(given: Partial<Parameters<typeof feedOf>[0]> = {}) {
  const { item: box, ...feed } = await feedOf({ data: read(), ...given });
  return { ...feed, kind: box('trip').getByTestId('timeline.item.kind'), ...documentIn(box('trip')) };
}

/** A window a document is higher than, on a desktop's screen. */
async function lowWindow(height: number) {
  await page.viewport(1280, height);
  await commands.desktopScreen();
}

describe('A section Pilot settled', () => {
  test('is one line in the inline document: Pilot’s mark, the heading’s words, the answer, the note clipped under them; consecutive lines one list', async () => {
    const { text, lists, line, blocks, blockAt, kind, segments, segment, send } = await tripInline();

    expect(classesIn(text)).toEqual(FOLDED);
    await expect.element(lists.first().getByTestId('timeline.settled.line')).toHaveLength(2);
    await expect.element(lists.last().getByTestId('timeline.settled.line')).toHaveLength(1);

    const tent = line('D1');
    await expect.element(tent.avatar).toHaveAttribute('title', 'Pilot');
    await expect.element(tent.heading).toHaveTextContent('Which tent?');
    await expect.element(tent.heading.css('strong')).toHaveTextContent('tent');
    await expect.element(tent.answer).toHaveTextContent('Dome');
    await expect.element(tent.note).toHaveTextContent('Rain is forecast.');
    const pitch = line('Q1');
    await expect.element(pitch.heading).toHaveTextContent('Where do we pitch?');
    await expect.element(pitch.answer).toHaveTextContent('Lake Garda');
    await expect.element(pitch.note).toHaveTextContent(LONG_NOTE);
    const bikes = line('D3');
    await expect.element(bikes.avatar).toHaveAttribute('title', 'Pilot');
    await expect.element(bikes.answer).toHaveTextContent("Deferred to the project's end");
    await expect.element(bikes.note).toHaveTextContent('Once we know who comes.');

    // The note is a line of its own under the line's first, clipped to it.
    const [first, note] = [boxOf(pitch.heading), boxOf(pitch.note)];
    expect(note.top).toBeGreaterThanOrEqual(first.bottom - 1);
    expect(note.height).toBeLessThan(first.height);
    expect(pitch.note.element().scrollWidth).toBeGreaterThan(pitch.note.element().clientWidth);

    // Nothing of a collapsed section is drawn but its line, and the person's own block stands whole.
    await expect.element(blocks).toHaveLength(1);
    await expect.element(blockAt('A1').root).toBeVisible();
    expect(text.element().textContent).not.toContain('The forecast says rain all weekend.');
    expect(textsOf(text.css('h2'))).toEqual(['Book the van']);

    // The kind's count, the bar and Send answers count each as the answered block it is.
    await expect.element(kind).toHaveTextContent('Document · 4');
    await expect.element(segments).toHaveLength(4);
    for (const id of ['D1', 'Q1', 'D3']) await expect.element(segment(id)).toHaveClass('done');
    await expect.element(segment('A1')).not.toHaveClass('done');
    await expect.element(send).toBeDisabled();
  });

  test('opens to the whole section on a click, under its head, its block read closed, and stays open as the timeline is read again', async () => {
    const { text, line, lines, head, blockAt, redraw } = await tripInline();

    await expect.element(line('D1').root).toHaveAttribute('aria-expanded', 'false');
    await line('D1').root.click();
    expect(classesIn(text)).toEqual(['prose', 'settled-head', 'prose', 'block answered', 'settled-lines', 'prose', 'block open', 'settled-lines']);
    // The head stands in the heading's place: Pilot's mark and its words, the prose under it.
    await expect.element(head('D1').avatar).toHaveAttribute('title', 'Pilot');
    await expect.element(head('D1').heading).toHaveTextContent('Which tent?');
    await expect.element(head('D1').heading.css('strong')).toHaveTextContent('tent');
    await expect.element(head('D1').root).toHaveAttribute('aria-expanded', 'true');
    await expect.element(head('D1').root).toHaveAttribute('title', 'Show only the line');
    expect(textsOf(text.css('h2'))).toEqual(['Book the van']);
    await expect.element(text.css(':scope > .prose').nth(1)).toHaveTextContent('The forecast says rain all weekend.');
    const tent = blockAt('D1');
    await expect.element(tent.root).toHaveAttribute('data-closed', 'true');
    await expect.element(tent.options).toHaveLength(1);
    await expect.element(tent.options.css('.label')).toHaveTextContent('Dome');
    await expect.element(tent.note).toHaveTextContent('Rain is forecast.');
    await expect.element(tent.who.css('.avatar')).toHaveAttribute('title', 'Pilot');
    await expect.element(lines).toHaveLength(2);

    await redraw({ data: read() });
    await expect.element(tent.root).toBeVisible();
    expect(line('D1').root.query()).toBeNull();
  });

  test('folds back to its line from its head, and opens again on its line and on a segment', async () => {
    const { text, line, head, blockAt, segment, redraw } = await tripInline();
    const tent = blockAt('D1').root;

    await line('D1').root.click();
    await expect.element(tent).toBeVisible();
    await head('D1').root.click();
    expect(head('D1').root.query()).toBeNull();
    expect(tent.query()).toBeNull();
    expect(classesIn(text)).toEqual(FOLDED);
    await expect.element(line('D1').answer).toHaveTextContent('Dome');
    await expect.element(line('D1').note).toHaveTextContent('Rain is forecast.');

    await line('D1').root.click();
    await expect.element(tent).toBeVisible();
    await head('D1').root.click();
    await segment('D1').click();
    await expect.element(tent).toBeInViewport();
    await expect.element(head('D1').root).toBeVisible();

    // Folded, it stays so as the timeline is read again.
    await head('D1').root.click();
    await redraw({ data: read() });
    await expect.element(line('D1').root).toBeVisible();
    expect(tent.query()).toBeNull();
  });

  test('hands the keyboard focus from its line to its head as it opens, and back to its line as it folds', async () => {
    const { line, lists, head, segment } = await tripInline();

    // A line among others in its list, then the last one left in it.
    for (const id of ['Q1', 'D1']) {
      (line(id).root.element() as HTMLElement).focus();
      await userEvent.keyboard('{Enter}');
      await expect.element(head(id).root).toHaveFocus();
      await userEvent.keyboard('{Enter}');
      await expect.element(line(id).root).toHaveFocus();
      await userEvent.keyboard('{Enter}');
      await expect.element(head(id).root).toHaveFocus();
    }
    await expect.element(lists).toHaveLength(1);

    // A segment opens a section without taking the focus to its head.
    await userEvent.keyboard('{Enter}');
    await expect.element(line('D1').root).toHaveFocus();
    await segment('D1').click();
    await expect.element(head('D1').root).toBeVisible();
    await expect.element(head('D1').root).not.toHaveFocus();
  });

  test('opens on a segment, which goes to its block and flashes it', async () => {
    await lowWindow(520);
    const { line, head, blockAt, segment, topOf } = await tripInline();

    await segment('Q1').click();
    const pitch = blockAt('Q1').root;
    await expect.element(pitch).toHaveClass('flash');
    await expect.element(pitch).toBeInViewport();
    await expect.poll(() => topOf(head('Q1').root)).toBe(BLOCK_MARGIN);
    expect(line('Q1').root.query()).toBeNull();
    await expect.element(line('D1').root).toBeVisible();
  });

  test('opens at its block’s address, which goes to the block', async () => {
    await lowWindow(520);
    const { line, head, blockAt, topOf } = await tripInline({ data: read(6), address: { item: 'trip', block: 'Q1', press: undefined } });

    const pitch = blockAt('Q1').root;
    await expect.element(pitch).toHaveClass('flash');
    await expect.element(pitch).toBeInViewport();
    await expect.poll(() => topOf(head('Q1').root)).toBe(BLOCK_MARGIN);
    expect(line('Q1').root.query()).toBeNull();
    await expect.element(line('D1').root).toBeVisible();
  });
});

describe('A section Pilot settled in the document’s tab', () => {
  test('is its line in the body, and a segment in the head opens it and goes to the block', async () => {
    await lowWindow(420);
    const { root } = await sheetOf({ data: documentOf({ title: 'The trip', body: TRIP }) });
    const { text, line, lines, head, blocks, blockAt, segments, segment } = documentIn(root);

    expect(classesIn(text)).toEqual(FOLDED);
    await expect.element(line('D1').heading).toHaveTextContent('Which tent?');
    await expect.element(line('D3').answer).toHaveTextContent("Deferred to the project's end");
    await expect.element(blocks).toHaveLength(1);
    await expect.element(segments).toHaveLength(4);

    await segment('D3').click();
    const bikes = blockAt('D3');
    await expect.element(bikes.root).toHaveClass('flash');
    await expect.element(bikes.root).toBeInViewport();
    await expect.element(bikes.deferred).toMatchTextContent("Deferred to the project's end");
    expect(line('D3').root.query()).toBeNull();
    await expect.element(head('D3').heading).toHaveTextContent('How many bikes?');

    await line('Q1').root.click();
    await expect.element(blockAt('Q1').said.css('.said')).toHaveTextContent('Lake Garda');
    await expect.element(lines).toHaveLength(1);
  });

  test('is its line in the done view, and opens there on a click', async () => {
    const body = [prose('We leave on Friday.'), ...section('Which tent?', TENT), ...section('How many bikes?', BIKES)];
    const { screen, root } = await sheetOf({ data: documentOf({ title: 'The trip', body, done: done({ cause: 'settled', by: PILOT }) }) });
    const { line, lists, lines, head, blocks, blockAt } = documentIn(root);

    await expect.element(screen.getByTestId('overlay.done-chip')).toHaveTextContent('Done');
    await expect.element(lists).toHaveLength(1);
    await expect.element(lines).toHaveLength(2);
    expect(blocks.query()).toBeNull();

    await line('D1').root.click();
    const tent = blockAt('D1');
    await expect.element(tent.root).toHaveAttribute('data-closed', 'true');
    await expect.element(tent.options).toHaveLength(1);
    await expect.element(tent.options.css('.label')).toHaveTextContent('Dome');
    await expect.element(lines).toHaveLength(1);

    await head('D1').root.click();
    await expect.element(lines).toHaveLength(2);
    expect(blocks.query()).toBeNull();
  });
});
