/**
 * Where an address of the timeline lands (F97, F185.7): where reading starts, an item's top at the
 * top of the view, whatever its height, and a block's own section's heading where it has one, else
 * the block's top; the flash on the item or the block, never both. An address the timeline draws
 * nothing for leaves it at its end. In a page that is hidden it lands as the page is shown, at the last
 * address also where that comes just then.
 */

import { describe, expect, test } from 'vitest';
import { commands, page, type Locator } from 'vitest/browser';
import type { BodyPart, TimelineItem } from '@/hooks/use-timeline';
import { onceSized } from 'pilot-ui';
import { putUnsentText } from '@/hooks/use-unsent-text';
import { boxOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { BLOCK_MARGIN, endFlash, feedOf, ITEM_MARGIN } from '@/testing/feed';
import { newToasts } from '@/testing/mount';
import { ADA } from '@/testing/on-timeline';
import { block, done, item, option, prose, timeline } from '@/testing/timeline';

const opening = item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Plan the camping trip.' });
/** Enough notices after what is gone to that the feed, at its end, shows none of it. */
const notices = Array.from({ length: 12 }, (_, index) =>
  item({ id: `n${index + 1}`, kind: 'notice', title: `Notice ${index + 1}`, body: [prose('A notice that takes\n\na few lines\n\nof the timeline.')] }),
);

const TENT = block({ options: [option('Dome', { text: 'up in five minutes' }), option('Tunnel')] });
const ASK: BodyPart[] = [prose('Which tent for the trip?'), { type: 'block', block: TENT }];
/** An ask under a heading of its own, after words outside every section. */
const HEADED: BodyPart[] = [
  prose('We leave on Friday.'),
  prose('## Which tent?\n\nThe forecast says rain all weekend.\n\nWhich tent for the trip?', TENT.id),
  { type: 'block', block: { ...TENT, section: { heading: 'Which tent?' } } },
];
const decision = item({ id: 'tent', title: 'Which tent?', body: ASK });

/** The feed opened at an address of `which`, or of a block of it, the notices after it. */
async function openedAt(which: TimelineItem, blockId: string | null = null) {
  const items = which.kind === 'opening' ? [opening, ...notices] : [opening, which, ...notices];
  const { item: box, root: feed, ...rest } = await feedOf({ data: timeline(items), address: { item: which.id, block: blockId, press: undefined } });
  const root = box(which.id);
  return { ...rest, feed, root, block: root.getByTestId('timeline.block') };
}

describe('An item’s address', () => {
  test('of an item taller than the view puts its top at the top of the view, not its middle', async () => {
    await page.viewport(1280, 520);
    await commands.desktopScreen();
    const paragraphs = Array.from({ length: 30 }, (_, index) => `Paragraph ${index + 1} of the trip.`).join('\n\n');
    const at = await openedAt({ ...decision, body: [prose(paragraphs), ...ASK] });

    await expect.element(at.root).toHaveClass('flash');
    await expect.poll(() => at.topOf(at.root)).toBe(ITEM_MARGIN);
    expect(boxOf(at.root).height).toBeGreaterThan(boxOf(at.feed).height);
    await expect.element(at.block).not.toBeInViewport();
  });

  test('of the opening goes to the opening and flashes its words', async () => {
    const at = await openedAt(opening);

    await expect.element(at.root).toHaveClass('flash');
    await expect.element(at.root).toBeInViewport();
    await expect.poll(() => at.topOf(at.root)).toBe(ITEM_MARGIN);
    endFlash(at.root);
    await expect.element(at.root).not.toHaveClass('flash');
  });

  test('that the timeline draws nothing for leaves it at its end', async () => {
    const toasts = newToasts();
    const data = timeline([opening, decision, ...notices]);
    const { screen, fromEnd } = await feedOf({ data, address: { item: 'nowhere', block: null, press: undefined } }, { toasts });

    // It is gone to once the read it asks for has landed without it, which the toast then says.
    await expect.poll(() => toasts.showError.mock.calls.length).toBe(1);
    await expect.poll(fromEnd).toBeLessThan(2);
    expect(screen.css('.fresh, .flash').elements()).toEqual([]);
  });
});

describe('A block’s address', () => {
  test('goes to the block, its top at the top of the view where it has no section of its own, and flashes it, not its item', async () => {
    const at = await openedAt(decision, 'D1');

    await expect.element(at.block).toHaveClass('flash');
    await expect.element(at.block).toBeInViewport();
    await expect.poll(() => at.topOf(at.block)).toBe(BLOCK_MARGIN);
    await expect.element(at.root).not.toHaveClass('flash');
    endFlash(at.block);
    await expect.element(at.block).not.toHaveClass('flash');
    expect(at.fromEnd()).toBeGreaterThan(100);
  });

  test.each([
    { within: 'a document', which: item({ id: 'trip', kind: 'document', title: 'The trip', body: HEADED, word_count: 20 }) },
    { within: 'a one-ask item', which: item({ id: 'tent', title: 'Which one?', body: HEADED }) },
  ])('with a section of its own puts the section’s heading at the top of the view, and flashes the block: in $within', async ({ which }) => {
    const at = await openedAt(which, 'D1');

    await expect.element(at.block).toHaveClass('flash');
    await expect.poll(() => at.topOf(at.root.getByRole('heading', { name: 'Which tent?' }))).toBe(BLOCK_MARGIN);
    await expect.element(at.root).not.toHaveClass('flash');
    endFlash(at.block);
    await expect.element(at.block).not.toHaveClass('flash');
  });

  test('of a confirmation goes to its card’s block', async () => {
    const push = block({ id: 'C1', confirmation: true, proposal: 'Push the release' });
    const at = await openedAt(item({ id: 'push', kind: 'confirmation', title: 'Push it?', body: [prose('The tag is cut.'), { type: 'block', block: push }] }), 'C1');

    await expect.element(at.block).toHaveAttribute('data-block-id', 'C1');
    await expect.element(at.block).toHaveClass('flash');
    await expect.element(at.block.getByTestId('timeline.confirm.yes')).toBeInViewport();
    await expect.poll(() => at.topOf(at.block)).toBe(BLOCK_MARGIN);
    await expect.element(at.root).not.toHaveClass('flash');
    endFlash(at.block);
    await expect.element(at.block).not.toHaveClass('flash');
  });

  test('goes to its item where the timeline draws no such block: a done item’s line', async () => {
    const answered = block({ id: 'Q1', kind: 'question', answer: 'The quiet one', by: ADA, at: '2026-10-20T09:20:00Z' });
    const at = await openedAt(item({ id: 'lake', kind: 'question', title: 'Which lake?', body: [{ type: 'block', block: answered }], done: done({ by: ADA }) }), 'Q1');

    await expect.element(at.root.getByTestId('timeline.line')).toBeVisible();
    await expect.element(at.root).toHaveClass('flash');
    await expect.element(at.root).toBeInViewport();
    await expect.poll(() => at.topOf(at.root)).toBe(ITEM_MARGIN);
  });

  test('goes to its item where the timeline draws no such block: a block the item lacks', async () => {
    const at = await openedAt(decision, 'D9');

    await expect.element(at.root).toHaveClass('flash');
    await expect.element(at.root).toBeInViewport();
    await expect.poll(() => at.topOf(at.root)).toBe(ITEM_MARGIN);
    await expect.element(at.block).not.toHaveClass('flash');
  });
});

describe('In a page hidden and shown again', () => {
  const headed = item({ id: 'trip', kind: 'document', title: 'The trip', body: HEADED, word_count: 20 });
  const data = timeline([opening, headed, decision, ...notices]);
  const at = (which: string, blockId: string | null = null, press?: number) => ({ item: which, block: blockId, press });
  /** What flashes, each by its item's id or its block's. */
  const flashing = (screen: Awaited<ReturnType<typeof feedOf>>['screen']) => screen.css('.flash').elements().map((each) => each.getAttribute('data-block-id') ?? each.getAttribute('data-item-id'));
  const frames = () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));

  test('it lands as the page is shown where it does on a page in sight, at the last of two addresses alone, and once', async () => {
    const heading = (box: (id: string) => Locator) => box('trip').getByRole('heading', { name: 'Which tent?' });
    const inSight = await feedOf({ data });
    await expect.poll(inSight.fromEnd).toBeLessThan(2);
    // In the draw that brings the address.
    await inSight.redraw({ address: at('tent') });
    expect(inSight.topOf(inSight.item('tent'))).toBe(ITEM_MARGIN);
    await inSight.redraw({ address: at('trip', 'D1') });
    expect(inSight.topOf(heading(inSight.item))).toBe(BLOCK_MARGIN);
    await inSight.screen.unmount();

    const { screen, item: box, root, topOf, fromEnd, scrollTop, redraw } = await feedOf({ data });
    await expect.poll(fromEnd).toBeLessThan(2);
    await hidePage();
    await redraw({ address: at('opening') });
    await redraw({ address: at('tent') });
    await showPage();
    expect(topOf(box('tent'))).toBe(ITEM_MARGIN);
    await expect.poll(() => flashing(screen)).toEqual(['tent']);

    // The same thing at a later press; what came meanwhile stands over it.
    await hidePage();
    const more = timeline([opening, item({ id: 'n0', kind: 'notice', title: 'Notice 0', body: [prose('It rains.')] }), headed, decision, ...notices]);
    await redraw({ address: at('trip', 'D1', 1) });
    await redraw({ address: at('trip', 'D1', 2), data: more });
    await showPage();
    expect(topOf(heading(box))).toBe(BLOCK_MARGIN);
    await expect.element(box('trip').getByTestId('timeline.block')).toHaveClass('flash');

    root.element().scrollTop = 40;
    await hidePage();
    await redraw({ address: at('trip', 'D1', 2), data: timeline([...more.items, item({ id: 'last', kind: 'notice', title: 'The last' })]) });
    await showPage();
    await frames();
    expect(scrollTop()).toBe(40);
  });

  test.each([
    { on: 'a desktop', window: [1280, 720], stood: 5 },
    { on: 'a phone, whose timeline is at its very top then', window: [390, 844], stood: 0 },
  ] as const)('one that comes with its address lands there and not at its end, on $on', async ({ window: [width, height], stood }) => {
    await page.viewport(width, height);
    const inSight = await feedOf({ data, address: at('opening') });
    expect(inSight.scrollTop()).toBe(stood);
    const top = inSight.topOf(inSight.item('opening'));
    await inSight.screen.unmount();

    // Its items there as it comes, and read later.
    for (const first of [data, undefined]) {
      await hidePage();
      const { screen, item: box, topOf, scrollTop, redraw } = await feedOf({ data: first, address: at('opening') });
      if (first === undefined) await redraw({ data });
      await showPage();
      expect(topOf(box('opening'))).toBe(top);
      expect(scrollTop()).toBe(stood);
      await expect.poll(() => flashing(screen)).toEqual(['opening']);
      // Nor does what comes take it to its end.
      await redraw({ data: timeline([...data.items, item({ id: 'last', kind: 'notice', title: 'The last' })]) });
      await frames();
      expect(scrollTop()).toBe(stood);
      await screen.unmount();
    }
  });

  test('one that comes meanwhile stands at its item as on a page in sight, a text kept in the field over that too', async () => {
    putUnsentText('lake/Q1/answer', 'The north shore,\nunder the trees,\nnot too far from the water,\nand near the shop.');
    const lake = item({ id: 'lake', kind: 'question', title: 'Which lake?', body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question' }) }] });
    const asked = timeline([opening, lake, decision, ...notices]);
    const inSight = await feedOf({ data: asked, address: at('tent') });
    const [stood, height] = [inSight.scrollTop(), boxOf(inSight.item('lake')).height];
    await inSight.screen.unmount();

    await hidePage();
    const { item: box, topOf, scrollTop } = await feedOf({ data: asked, address: at('tent') });
    await showPage();
    // The field has its text's height a frame later, and moves the item under it.
    await expect.poll(() => boxOf(box('lake')).height).toBe(height);
    expect(scrollTop()).toBe(stood);
    expect(topOf(box('tent'))).toBe(ITEM_MARGIN);
  });

  test.each([
    { comes: 'in the frame of the showing', when: (then: () => void) => then() },
    { comes: 'in the next one', when: (then: () => void) => void requestAnimationFrame(then) },
  ])('the last of two links stands where it does on a page in sight, where it comes $comes', async ({ when }) => {
    const { screen, item: box, root, topOf, fromEnd, redraw } = await feedOf({ data });
    await expect.poll(fromEnd).toBeLessThan(2);
    await hidePage();
    await redraw({ address: at('opening') });
    const last = new Promise((done) => onceSized(root.element(), () => when(() => done(redraw({ address: at('tent') })))));
    await showPage();
    await last;
    await frames();
    expect(topOf(box('tent'))).toBe(ITEM_MARGIN);
    await expect.poll(() => flashing(screen)).toContain('tent');
  });

  test.each([
    { comes: 'then', late: true },
    { comes: 'meanwhile', late: false },
  ])('one that comes $comes lands where it does on a page in sight, where the timeline has no width yet as the page is shown, as beside a panel that has still to take its own', async ({ late }) => {
    await hidePage();
    const { screen, item: box, root, topOf, redraw } = await feedOf({ data, address: at('opening') });
    if (!late) await redraw({ address: at('tent') });
    const stage = screen.css('.stage').element() as HTMLElement;
    stage.style.width = '0px';
    const shown = showPage();
    if (late) await redraw({ address: at('tent') });
    await shown;
    expect(boxOf(root)).toMatchObject({ width: 0 });
    expect(boxOf(root).height).toBeGreaterThan(0);
    stage.style.width = '';
    await frames();
    expect(topOf(box('tent'))).toBe(ITEM_MARGIN);
    await expect.poll(() => flashing(screen)).toEqual(['tent']);
  });

  test('an address left again before the page is shown is not gone to', async () => {
    const { screen, fromEnd, redraw } = await feedOf({ data });
    await expect.poll(fromEnd).toBeLessThan(2);
    await hidePage();
    await redraw({ address: at('tent') });
    await redraw({ address: null });
    await showPage();
    await frames();
    expect(fromEnd()).toBeLessThan(2);
    expect(flashing(screen)).toEqual([]);
  });

  test('an address that the timeline draws nothing for leaves it at its end, which the toast says as the page is shown', async () => {
    const toasts = newToasts();
    const { screen, fromEnd, redraw } = await feedOf({ data }, { toasts });
    await hidePage();
    await redraw({ address: at('nowhere') });
    await frames();
    await showPage();
    await expect.poll(() => toasts.showError.mock.calls.length).toBe(1);
    expect(fromEnd()).toBeLessThan(2);
    expect(flashing(screen)).toEqual([]);
  });
});
