/**
 * The banner of the first open urgent item (F10.2), its "+<n>" for the others and its Show; and
 * "N open above" (F11), the chip that counts the items to act on scrolled out above and scrolls to
 * the nearest. Which items have the banner is rows.test.ts's, which can be acted on
 * src/hooks/use-timeline.test.ts's.
 */

import { describe, expect, test } from 'vitest';
import { commands, page, type Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { endFlash, feedOf, ITEM_MARGIN } from '@/testing/feed';
import { ADA } from '@/testing/on-timeline';
import { block, done, item, prose, timeline } from '@/testing/timeline';

/** A phone's zoom until a size is picked, 107 % (pilot-ui's size.ts). */
const PHONE_ZOOM = 32 / 30;

const opening = item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Plan the camping trip.' });
const ask = (id: string, title: string, over: Partial<TimelineItem> = {}) =>
  item({ id, kind: 'question', title, body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question' }) }], ...over });
/** A question you answered: a done line. */
const answered = (each: TimelineItem): TimelineItem => ({
  ...each,
  body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question', answer: 'Yes', by: ADA, at: '2026-10-20T09:20:00Z' }) }],
  done: done({ by: ADA }),
});
const lines = (count: number, from: string) => Array.from({ length: count }, (_, index) => answered(ask(`${from}${index + 1}`, `Answered ${index + 1}`)));
const notices = Array.from({ length: 12 }, (_, index) =>
  item({ id: `n${index + 1}`, kind: 'notice', title: `Notice ${index + 1}`, body: [prose('A notice that takes\n\na few lines\n\nof the timeline.')] }),
);

const storm = ask('storm', 'Storm coming?', { urgent: true });
const flood = item({ id: 'flood', kind: 'notice', title: 'Flood', body: [prose('The river rises.')], urgent: true });
const drought = ask('drought', 'Drought?', { urgent: true });

/** The banner's parts, and their boxes, left to right: its title, its "+<n>" where it has one, and Show. */
function partsOf(banner: Locator) {
  const [title, more, show] = ['title', 'more', 'show'].map((part) => banner.getByTestId(`timeline.banner.${part}`));
  return { title, more, show, boxes: () => ({ whole: boxOf(banner), title: boxOf(title), more: more.query()?.getBoundingClientRect(), show: boxOf(show) }) };
}

describe('An urgent item’s banner', () => {
  test('stands pinned to the top, its title in the room its other parts leave, “+n” for the others, and Show with room on its left', async () => {
    const at = await feedOf({ data: timeline([opening, storm, flood, drought, ...notices]) });
    const banner = at.screen.getByTestId('timeline.banner');
    const { more, boxes } = partsOf(banner);
    await expect.element(banner).toMatchTextContent(/^Urgent\s*Storm coming\?\s*\+2\s*Show\s*$/);
    await expect.element(more).toHaveAttribute('aria-label', '2 more urgent items');

    const { whole, title, more: plus, show } = boxes();
    expect(plus!.left - title.right).toBeGreaterThanOrEqual(10);
    expect(show.left - plus!.right).toBeGreaterThanOrEqual(16);
    expect(title.width).toBeGreaterThan(whole.width / 2);
    // "+n" moves none of the bar's words off its middle: they stand as far from its top as from its bottom.
    expect(getComputedStyle(more.element()).marginTop).toBe('0px');
    expect(Math.abs(title.top - whole.top - (whole.bottom - title.bottom))).toBeLessThanOrEqual(1);

    const underTop = () => Math.abs(boxOf(at.screen.getByTestId('timeline.banners')).top - boxOf(at.root).top);
    await expect.poll(at.fromEnd).toBeLessThan(2);
    expect(underTop()).toBeLessThan(1);
    await at.scrollTo(0);
    expect(underTop()).toBeLessThan(1);

    await at.redraw({ data: timeline([opening, answered(storm), flood, drought, ...notices]) });
    await expect.element(more).toHaveAttribute('aria-label', '1 more urgent item');

    // The last one left has no “+n”, and Show the same room after its title.
    await at.redraw({ data: timeline([opening, answered(storm), flood, answered(drought), ...notices]) });
    await expect.element(banner).toMatchTextContent(/^Urgent\s*Flood\s*Show\s*$/);
    expect(more.query()).toBeNull();
    const alone = boxes();
    expect(alone.show.left - alone.title.right).toBeGreaterThanOrEqual(16);
  });

  test('on a phone keeps to one line, its triangle saying Urgent alone, a long title cut at its end with room before “+n” and Show', async () => {
    await page.viewport(390, 844);
    const title = 'Does the storm that comes over the lake tonight reach the camp before we strike it?';
    const { screen } = await feedOf({ data: timeline([opening, { ...storm, title }, drought]) });
    const banner = screen.getByTestId('timeline.banner');
    await expect.element(banner).toMatchTextContent(new RegExp(`^Urgent\\s*${title.replace('?', '\\?')}\\s*\\+1\\s*Show\\s*$`));

    const { title: words, boxes } = partsOf(banner);
    const { whole, title: cut, more, show } = boxes();
    expect(whole.height).toBeLessThan(48);
    expect(words.element().scrollWidth).toBeGreaterThan(words.element().clientWidth);
    expect(more!.left - cut.right).toBeGreaterThanOrEqual(10);
    expect(show.left - more!.right).toBeGreaterThanOrEqual(16);
    expect(show.right).toBeLessThan(whole.right);
    // The word is a screen reader's alone, and the title takes more of the banner than everything else in it.
    expect(boxOf(banner.getByText('Urgent', { exact: true })).width).toBeLessThanOrEqual(PHONE_ZOOM);
    expect(cut.width).toBeGreaterThan(whole.width / 2);
  });

  test('shows the item by its Show, its top at the top of the view under the banner, and flashed, the timeline staying there, and goes once the item is done', async () => {
    const items = [opening, storm, ...notices];
    const at = await feedOf({ data: timeline(items) });
    const [box, banner] = [at.item('storm'), at.screen.getByTestId('timeline.banner')];
    await expect.poll(at.fromEnd).toBeLessThan(2);
    await expect.element(box).not.toBeInViewport();
    await expect.element(box).not.toHaveClass('flash');

    await banner.click();
    await expect.element(box).toHaveClass('flash');
    await expect.element(box).toBeInViewport();
    await expect.poll(() => at.topOf(box)).toBe(ITEM_MARGIN);
    expect(boxOf(box).top).toBeGreaterThan(boxOf(banner).bottom);
    endFlash(box);
    await expect.element(box).not.toHaveClass('flash');
    await banner.click();
    await expect.element(box).toHaveClass('flash');

    const arrived = [...items, { ...notices[0], id: 'arrived', title: 'Arrived' }];
    await at.redraw({ data: timeline(arrived) });
    await expect.element(at.item('arrived')).toBeInTheDocument();
    await expect.element(box).toBeInViewport();
    expect(at.topOf(box)).toBe(ITEM_MARGIN);
    expect(at.fromEnd()).toBeGreaterThan(100);

    await at.redraw({ data: timeline(arrived.map((each) => (each.id === 'storm' ? answered(each) : each))) });
    await expect.element(box.getByTestId('timeline.line')).toBeVisible();
    await expect.element(banner).not.toBeInTheDocument();
  });

  test('shows the item by its Show on a timeline that does not scroll, which keeps following its end', async () => {
    const at = await feedOf({ data: timeline([opening, storm]) });
    const { scrollHeight, clientHeight } = at.root.element();
    expect(scrollHeight - clientHeight).toBeLessThan(1);

    await at.screen.getByTestId('timeline.banner').click();
    await expect.element(at.item('storm')).toHaveClass('flash');

    await at.redraw({ data: timeline([opening, storm, ...notices]) });
    await expect.element(at.item('n12')).toBeInTheDocument();
    await expect.poll(at.fromEnd).toBeLessThan(2);
    expect(at.scrollTop()).toBeGreaterThan(0);
  });
});

describe('“N open above”', () => {
  test('counts the items to act on scrolled out above, at the top of the timeline, and scrolls to the nearest', async () => {
    await page.viewport(1280, 600);
    const [first, second] = [ask('first', 'First ask'), ask('second', 'Second ask')];
    const at = await feedOf({ data: timeline([opening, first, ...lines(6, 'a'), second, ...lines(20, 'b')]) });
    const chip = at.screen.getByTestId('timeline.open-above');
    await expect.poll(at.fromEnd).toBeLessThan(2);

    await expect.element(chip).toHaveTextContent('2 open above');
    expect(boxOf(chip).top).toBeGreaterThanOrEqual(boxOf(at.root).top);
    expect(boxOf(chip).top).toBeLessThan(boxOf(at.root).top + 30);

    await chip.click();
    await expect.element(at.item('second')).toBeInViewport();
    // The jump lands at the item's top, its scroll margin clear of the chip.
    await expect.poll(() => at.topOf(at.item('second'))).toBe(ITEM_MARGIN);
    await expect.element(chip).toHaveTextContent('1 open above');
    // Under no preference it glides there (pilot-ui's motion.ts): in the press's own task, where a jump
    // is there at once, the timeline has not moved yet.
    await commands.emulateMedia({ reducedMotion: 'no-preference' });
    const before = at.scrollTop();
    (chip.element() as HTMLElement).click();
    expect(at.scrollTop()).toBe(before);
    await expect.element(at.item('first')).toBeInViewport();
    await expect.element(chip).not.toBeInTheDocument();
  });

  test('stays away for done lines above and for open items below', async () => {
    await page.viewport(1280, 600);
    const at = await feedOf({ data: timeline([opening, ...lines(20, 'a'), ask('last', 'Last ask')]) });
    const [last, chip] = [at.item('last'), at.screen.getByTestId('timeline.open-above')];
    await expect.poll(at.fromEnd).toBeLessThan(2);
    await expect.element(last).toBeInViewport();
    await expect.element(chip).not.toBeInTheDocument();

    await at.scrollTo(0);
    await expect.element(last).not.toBeInViewport();
    await expect.element(chip).not.toBeInTheDocument();
  });
});
