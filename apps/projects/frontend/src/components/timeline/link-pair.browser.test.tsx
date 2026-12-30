/**
 * The link icon, Lucide's link, immediately left of every Discuss, the two a pair (F187), on an open
 * item's head, a confirmation card's and a block's: off a phone on the thing's hover or keyboard
 * focus, taking no room until then, left of every icon the head shows always, on a block's head left
 * of who answered and when, so that nothing moves; a block's icon copies the block's link under its
 * section's heading (F187.3). On a phone the pair shows always, on a settled section's line and in the
 * Plan tab too, one column there, but on no done line, whose menu has *Copy link* beside *Discuss*
 * (item-line-phone.touch.test.tsx) (F187.2). A done line's off a phone is item-line-acts.browser.test.tsx's,
 * a settled section's settled.browser.test.tsx's, a plan's
 * src/components/projects/plan-popover.browser.test.tsx's, the overlay's heads'
 * src/components/overlay/overlay-head.browser.test.tsx's, and what the icon and the toast say of a copy
 * src/components/shared/link-button.browser.test.tsx's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { PlanPage } from '@/components/projects/plan-popover';
import { boxOf } from 'pilot-ui/testing/boxes';
import { copies } from 'pilot-ui/testing/clipboard';
import { stopClock } from 'pilot-ui/testing/clock';
import { documentIn, inline, section } from '@/testing/document';
import { boxOfItem } from '@/testing/item-box';
import { mount } from '@/testing/mount';
import { ADA } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { planNote, planTask } from '@/testing/plan';
import { block, confirmation, done, item, option, PILOT, prose } from '@/testing/timeline';

const AT = '2026-10-20T10:00:00Z';
const linkOf = (blockId: string) => `https://pilot.example.com/projects/camping/items/3-packing/blocks/${blockId}`;

/** A document of a section Pilot settled, a question answered by a person, and one open. */
const PACKING = inline({
  title: 'Packing',
  body: [
    prose('What we take.'),
    ...section('Which stove?', block({ options: [option('Gas'), option('Spirit')], answer: 'Gas', by: PILOT, at: AT, link: linkOf('D1-which-stove') })),
    ...section('How many pegs?', block({ id: 'Q1', kind: 'question', answer: 'Twelve', by: ADA, at: AT, link: linkOf('Q1-how-many-pegs') })),
    ...section('Which rope?', block({ id: 'Q2', kind: 'question', link: linkOf('Q2-which-rope') })),
  ],
});

/** The pair of an item's head, of a block's or of a line. */
const pairIn = (root: Locator, of: 'timeline.item' | 'timeline.block' | 'timeline.settled') => ({ link: root.getByTestId(`${of}.link`), discuss: root.getByTestId(`${of}.discuss`) });

/** The left button's box touches the right one's, level with it: no gap stands between them. */
function touching(left: Locator, right: Locator) {
  const [a, b] = [boxOf(left), boxOf(right)];
  expect(Math.abs(a.right - b.left)).toBeLessThan(1);
  expect(a.top).toBeCloseTo(b.top, 0);
}

/** The mouse off the item. */
async function away(root: Locator) {
  await userEvent.unhover(root);
  await expect.poll(() => root.element().matches(':hover')).toBe(false);
}

describe('The pair, off a phone,', () => {
  test('stands immediately left of Discuss on an item’s head on its hover or keyboard focus, taking no room until then, left of the copy the head shows always, which stays', async () => {
    const lamp = item({ kind: 'action', title: 'Light the hall', body: [prose('Plug the lamp in.'), { type: 'block', block: block({ id: 'A1', kind: 'action' }) }] });
    const folds = { fold: vi.fn(), unfold: vi.fn(), archived: false, pressedOn: () => false, busy: () => false };
    const { root, head, kind } = await boxOfItem(lamp, { folds });
    const { link, discuss } = pairIn(root, 'timeline.item');
    const copy = root.getByTestId('timeline.item.copy');

    await expect.element(copy).toBeVisible();
    for (const button of [link, discuss]) await expect.element(button).not.toBeVisible();
    const alone = boxOf(copy);
    await head.hover();
    for (const button of [link, discuss]) await expect.element(button).toBeVisible();
    await expect.element(link).toHaveAttribute('title', 'Copy the link');
    await expect.element(link).toHaveAccessibleName('Copy the link');
    await expect.element(link.css('svg')).toHaveClass('lucide-link');
    touching(link, discuss);
    touching(discuss, copy);
    expect(boxOf(copy)).toEqual(alone);

    // From the keyboard: the focus in the item shows them, and Tab goes on to them.
    await away(root);
    await expect.element(link).not.toBeVisible();
    (kind.element() as HTMLElement).focus();
    await expect.element(link).toBeVisible();
    for (const next of [link, discuss]) {
      await userEvent.tab();
      await expect.element(next).toHaveFocus();
    }
  });

  test('stands at the end of a confirmation card’s head on its hover', async () => {
    const { root, head } = await boxOfItem(item({ kind: 'confirmation', title: 'Ship 1.2?', body: [prose('The tag is cut.'), { type: 'block', block: confirmation() }] }));
    const { link, discuss } = pairIn(root, 'timeline.item');

    await expect.element(head).toBeVisible();
    await expect.element(link).not.toBeVisible();
    await head.hover();
    await expect.element(link).toBeVisible();
    touching(link, discuss);
    expect(boxOf(discuss).right).toBeCloseTo(boxOf(head).right, 0);
  });

  test('stands on a block’s head on the block’s own hover, left of who answered and when, which stay, and copies the block’s link under its section’s heading', async () => {
    const { root, head } = await boxOfItem(PACKING);
    const { blockAt } = documentIn(root);
    const [whole, answered, open] = [pairIn(root, 'timeline.item'), pairIn(blockAt('Q1').root, 'timeline.block'), pairIn(blockAt('Q2').root, 'timeline.block')];
    const pegs = blockAt('Q1');
    /** Who answered and when, from the block's head's top left. */
    const who = () => ({ x: boxOf(pegs.who).left - boxOf(pegs.head).left, y: boxOf(pegs.who).top - boxOf(pegs.head).top });

    await expect.element(pegs.who).toBeVisible();
    const alone = who();
    // The item's hover shows the item's alone.
    await head.hover();
    await expect.element(whole.link).toBeVisible();
    await expect.element(answered.link).not.toBeVisible();
    await pegs.head.hover();
    for (const button of [answered.link, answered.discuss]) await expect.element(button).toBeVisible();
    touching(answered.link, answered.discuss);
    expect(boxOf(answered.discuss).right).toBeLessThanOrEqual(boxOf(pegs.who).left);
    expect(who()).toEqual(alone);
    await expect.element(open.link).not.toBeVisible();

    // The check stands until the clock moves, as long as the test looks at it.
    stopClock();
    const copied = copies();
    await answered.link.click();
    await expect.element(answered.link).toHaveAttribute('data-copy-state', 'success');
    expect(await copied.text()).toBe(linkOf('Q1-how-many-pegs'));
    expect(await copied.html()).toBe(`<a href="${linkOf('Q1-how-many-pegs')}">How many pegs?</a>`);
  });
});

describe('On a phone the pair', () => {
  test('shows always on an open item’s head, a block’s head and a settled section’s line, and a done line has none', async () => {
    await page.viewport(390, 844);
    const { root, redraw } = await boxOfItem(PACKING);
    // Its one settled section's line is D1's.
    const [whole, answered, settled] = [pairIn(root, 'timeline.item'), pairIn(documentIn(root).blockAt('Q1').root, 'timeline.block'), pairIn(root, 'timeline.settled')];

    for (const button of [whole.link, whole.discuss, answered.link, settled.link]) await expect.element(button).toBeVisible();
    touching(whole.link, whole.discuss);

    const storm = item({ kind: 'notice', title: 'Storm tonight', body: [prose('Tie the tent down.')], done: done({ cause: 'marked', by: ADA }) });
    await redraw(storm);
    await expect.element(root.getByTestId('timeline.line')).toBeVisible();
    expect(root.getByTestId('timeline.line.link').query()).toBeNull();
  });

  test('shows always on the Plan tab’s steps, in one column, and on a step’s notes', async () => {
    await page.viewport(390, 844);
    const pitch = planTask('t1', 'done', { title: 'Pitch the tent by the lake before the storm comes in over the hills' });
    const cook = planTask('t2', 'in_progress', { title: 'Cook', notes: [planNote('n1', { summary: 'Pegs' })] });
    const screen = await mount(
      <div className="phone-page" data-tab="plan">
        <PlanPage projectId={own('camping')} tasks={[pitch, cook]} />
      </div>,
    );
    const steps = screen.getByTestId('project.plan.step');
    const links = steps.getByTestId('project.plan.step.link');
    /** The opacity of the pair a button of it stands in. */
    const opacity = (button: Locator) => getComputedStyle(button.element().closest('.pair')!).opacity;

    await expect.element(links).toHaveLength(2);
    for (const link of links.all()) expect(opacity(link)).toBe('1');
    expect(boxOf(links.first()).left).toBeCloseTo(boxOf(links.last()).left, 0);
    await steps.last().getByTestId('project.plan.step.notes-button').click();
    const note = screen.getByTestId('project.plan.step.notes.note.link');
    await expect.element(note).toBeInTheDocument();
    expect(opacity(note)).toBe('1');
  });
});
