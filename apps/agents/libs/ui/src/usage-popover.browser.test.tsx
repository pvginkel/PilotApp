/**
 * The usage ring's popover (F196.3, F196.4), on pilot-ui's plain popover surface: a press on the ring
 * opens it, and the ring again, a press outside, which does nothing else, or Esc closes it. It holds
 * the plan's limits, a line each with its name, when it resets and its share over its bar, which takes
 * the ring's amber and red, then the week by product; one Pilot has no words for under the usage
 * endpoint's own name; before any figures none; a stale reading's under their age. An open one follows
 * the figures. On a phone it spans the page under the bar. What may be pre-approved at its foot is
 * usage-ahead.browser.test.tsx's.
 */

import { useState } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { LAYERS, useEscape } from 'pilot-ui';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { cssColour } from 'pilot-ui/testing/colours';
import { barOf } from '../tests/bar';
import { usageLimit, usageOf } from './testing/usage';
import type { Usage } from './usage';

const PHONE = { width: 390, height: 844 };
/** The colours of a limit's bar: under 75%, from there and from 90%. */
const PRIMARY = 'hsl(var(--primary))';
const AMBER = 'hsl(32 90% 52%)';
const RED = 'hsl(4 72% 58%)';

/** Ten in the morning in Amsterdam, on Tuesday 20 October 2026. */
const MORNING = '2026-10-20T08:00:00Z';

/** The popover opened from the ring, on that morning. */
async function opened(usage: Usage) {
  stopClock(MORNING);
  const drawn = await barOf(usage);
  await drawn.ring.click();
  await expect.element(drawn.popover).toBeVisible();
  return drawn;
}

/** Each bar's colour, and how far it is filled, in per cent of its width as it is laid out. */
const fills = (bars: Locator) =>
  bars.elements().map((bar) => {
    const own = bar.firstElementChild!;
    return [getComputedStyle(own).backgroundColor, Math.round((own.getBoundingClientRect().width / bar.getBoundingClientRect().width) * 100)];
  });

/** What stands beside the bar and closes on Esc in the order of a sheet, once it is opened. */
function Sheet() {
  const [open, setOpen] = useState(false);
  useEscape(LAYERS.sheet, open, () => setOpen(false));
  return open ? <p>A sheet</p> : <button onMouseEnter={() => setOpen(true)}>Its opener</button>;
}

describe('The usage ring’s popover', () => {
  test('holds the plan’s limits, each with its reset and its share over its bar in the ring’s amber and red, then the week by product in the primary, and follows the figures as they move', async () => {
    const { popover, heading, limits, names, resets, shares, limitBars, byProduct, products, productNames, productShares, productBars, show } = await opened(
      usageOf({
        limits: [
          usageLimit({ kind: 'five_hour', share: 0.12, resets_at: '2026-10-20T10:00:00Z' }),
          // A fraction of a second off the minute, either way, as the endpoint gives them.
          usageLimit({ share: 0.62, resets_at: '2026-10-23T07:59:59.991Z' }),
          usageLimit({ kind: 'week_model', model: 'Heron', share: 0.75, resets_at: '2026-10-23T08:00:00.009Z' }),
          usageLimit({ kind: 'week_model', model: 'Egret', share: 0.91, resets_at: '2026-10-29T09:00:00Z' }),
        ],
        products: [
          { name: 'Workbench', share: 0.91 },
          { name: 'Sketchpad', share: 0.09 },
        ],
      }),
    );
    await expect.element(popover).toHaveAttribute('role', 'dialog');
    await expect.element(heading).toHaveTextContent('The plan’s limits');
    expect(limits.elements()).toHaveLength(4);
    expect(textsOf(names)).toEqual(['Five hours', 'Week, all models', 'Week, Heron', 'Week, Egret']);
    expect(textsOf(resets)).toEqual(['resets Tue 12:00', 'resets Fri 10:00', 'resets Fri 10:00', 'resets 29 Oct, 10:00']);
    expect(textsOf(shares)).toEqual(['12%', '62%', '75%', '91%']);
    const [primary, amber, red] = [PRIMARY, AMBER, RED].map(cssColour);
    expect(fills(limitBars)).toEqual([
      [primary, 12],
      [primary, 62],
      [amber, 75],
      [red, 91],
    ]);

    await expect.element(byProduct.getByRole('heading')).toHaveTextContent('The week by product');
    expect(products.elements()).toHaveLength(2);
    expect(textsOf(productNames)).toEqual(['Workbench', 'Sketchpad']);
    expect(textsOf(productShares)).toEqual(['91%', '9%']);
    // A product's share of the week is no limit: its bar stays the primary.
    expect(fills(productBars)).toEqual([
      [primary, 91],
      [primary, 9],
    ]);

    // The next figures, in the popover as it stands open.
    await show(usageOf({ share: 0.76, limits: [usageLimit({ share: 0.76 })], products: [{ name: 'Workbench', share: 1 }] }));
    expect(textsOf(shares)).toEqual(['76%']);
    expect(fills(limitBars)).toEqual([[amber, 76]]);
    expect(textsOf(productShares)).toEqual(['100%']);
  });

  test('stands under the ring on the page’s surface, and closes on the ring again, on a press outside it, which does nothing else, and on Esc', async () => {
    const beside = vi.fn();
    const { screen, ring, popover, heading } = await barOf(
      usageOf(),
      <button type="button" onClick={beside}>
        Beside it
      </button>,
    );
    await expect.element(ring).toHaveAttribute('aria-expanded', 'false');
    await ring.click();
    await expect.element(ring).toHaveAttribute('aria-expanded', 'true');
    await expect.element(popover).toBeVisible();
    expect(getComputedStyle(popover.element()).backgroundColor).toBe(cssColour('hsl(var(--background))'));
    const [own, box] = [ring, popover].map(boxOf);
    expect(box.y).toBeCloseTo(own.bottom + 10, 0);
    expect(box.right).toBeCloseTo(own.right, 0);
    expect(box.width).toBe(360);
    // A press in it is no press outside.
    await heading.click();
    await expect.element(popover).toBeVisible();

    await ring.click();
    await expect.element(popover).not.toBeInTheDocument();
    await expect.element(ring).toHaveAttribute('aria-expanded', 'false');

    const button = screen.getByRole('button', { name: 'Beside it' });
    await ring.click();
    await button.click();
    await expect.element(popover).not.toBeInTheDocument();
    expect(beside).not.toHaveBeenCalled();
    await button.click();
    expect(beside).toHaveBeenCalledOnce();

    await ring.click();
    await expect.element(popover).toBeVisible();
    await userEvent.keyboard('{Escape}');
    await expect.element(popover).not.toBeInTheDocument();
  });

  test('stands in Esc’s order where the page has it: after a sheet that was opened before it', async () => {
    const { screen, ring, popover } = await barOf(usageOf(), <Sheet />);
    await screen.getByRole('button', { name: 'Its opener' }).hover();
    const sheet = screen.getByText('A sheet');
    await expect.element(sheet).toBeVisible();
    await ring.click();
    await expect.element(popover).toBeVisible();

    await userEvent.keyboard('{Escape}');
    await expect.element(sheet).not.toBeInTheDocument();
    await expect.element(popover).toBeVisible();
    await userEvent.keyboard('{Escape}');
    await expect.element(popover).not.toBeInTheDocument();
  });

  test('has a limit Pilot has no words for as a line like the others, under the endpoint’s own name for it, or with none as another limit', async () => {
    const { names, resets, shares, limitBars } = await opened(
      usageOf({
        limits: [
          usageLimit({ share: 0.4 }),
          usageLimit({ kind: 'other', name: 'monthly_all', share: 0.33 }),
          usageLimit({ kind: 'other', name: 'monthly_scoped', model: 'Heron', share: 0.8, resets_at: null }),
          usageLimit({ kind: 'other', share: 0.05, resets_at: null }),
          usageLimit({ kind: 'other', model: 'Egret', share: 0.06, resets_at: null }),
        ],
      }),
    );
    expect(textsOf(names)).toEqual(['Week, all models', 'monthly_all', 'monthly_scoped, Heron', 'Another limit', 'Another limit, Egret']);
    expect(textsOf(shares)).toEqual(['40%', '33%', '80%', '5%', '6%']);
    // One the endpoint gives no reset for says none.
    expect(resets.elements()).toHaveLength(2);
    expect(fills(limitBars)[3][1]).toBe(5);
  });

  test('holds the week’s limit alone where the reading came without an answer, and before any figures says that there are none yet', async () => {
    const { ring, heading, none, limits, names, resets, shares, byProduct, show } = await opened(usageOf({ share: 0.43, limits: [usageLimit({ share: 0.43 })], products: [] }));
    expect(limits.elements()).toHaveLength(1);
    expect(textsOf(names)).toEqual(['Week, all models']);
    expect(textsOf(resets)).toEqual(['resets Fri 10:00']);
    expect(textsOf(shares)).toEqual(['43%']);
    expect(byProduct.query()).toBeNull();
    expect(none.query()).toBeNull();

    await show(usageOf({ share: null, limits: [], products: [] }));
    await expect.element(none).toHaveTextContent('No figures to show yet');
    expect(limits.query()).toBeNull();
    await expect.element(heading).toHaveTextContent('The plan’s limits');
    await expect.element(ring).toHaveAccessibleName('The week’s usage: no figure to show');
  });

  test('says how old a stale reading’s figures are, and keeps them under their age once the week counts as reset and the ring is empty', async () => {
    const limits = [usageLimit({ kind: 'five_hour', share: 0.1 }), usageLimit({ share: 0.58 })];
    const { ring, heading, names, shares, products, show } = await opened(usageOf({ share: 0.58, limits }));
    await expect.element(heading).toHaveTextContent('The plan’s limits');

    // Taken at 09:20 in Amsterdam.
    const stale = usageOf({ share: 0.58, as_of: '2026-10-20T07:20:00Z', limits });
    await show(stale);
    await expect.element(heading).toHaveTextContent('The plan’s limits, as of 09:20');
    await expect.element(ring).toHaveAccessibleName('The week’s usage: 58% of the quota');

    await show({ ...stale, share: null });
    await expect.element(heading).toHaveTextContent('The plan’s limits, as of 09:20');
    await expect.element(ring).toHaveAccessibleName('The week’s usage: no figure to show');
    expect(textsOf(names)).toEqual(['Five hours', 'Week, all models']);
    expect(textsOf(shares)).toEqual(['10%', '58%']);
    expect(products.elements()).toHaveLength(2);

    // The next poll that works: the age goes, and the ring has its share again.
    await show(usageOf({ share: 0.03 }));
    await expect.element(heading).toHaveTextContent('The plan’s limits');
    await expect.element(ring).toHaveAccessibleName('The week’s usage: 3% of the quota');
  });

  test('has what may be pre-approved for the next halt at its foot, and no section where nothing may be', async () => {
    const ahead: Usage['ahead'] = { ahead_of: 0.9, offers: [{ kind: 'allowance', target: 0.95 }, { kind: 'run_out', target: null }], given: null };
    const { popover, limits, ahead: section, show } = await opened(usageOf({ ahead }));
    await expect.element(section).toBeVisible();
    await expect.element(section.getByRole('group')).toHaveAccessibleName('When the week reaches 90%');
    await show(usageOf({ share: 0.98, ahead: null }));
    expect(section.query()).toBeNull();
    await expect.element(popover).toBeVisible();
    expect(limits.elements()).toHaveLength(1);
  });

  test('spans the page under the bar on a phone, 8px in from each side, 420px at most, a long name wrapping beside its share', async () => {
    await page.viewport(PHONE.width, PHONE.height);
    const { bar, ring, popover, names, shares, limitBars, productNames, productShares, productBars } = await barOf(
      usageOf({
        limits: [usageLimit({ share: 0.4 }), usageLimit({ kind: 'other', name: 'a_limit_whose_name_is_longer_than_its_line_has_room_for', share: 0.5 })],
        products: [{ name: 'A workbench whose name is longer than its row has room for', share: 1 }],
      }),
    );
    await ring.click();
    await expect.element(popover).toBeVisible();
    const box = boxOf(popover);
    expect(box.x).toBeCloseTo(8, 0);
    expect(box.width).toBeCloseTo(PHONE.width - 16, 0);
    expect(box.y).toBeCloseTo(boxOf(bar).bottom + 6, 0);
    const oneLine = boxOf(names.nth(0)).height;
    for (const { name, share, fill } of [
      { name: names.nth(1), share: shares.nth(1), fill: limitBars.nth(1) },
      { name: productNames, share: productShares, fill: productBars },
    ]) {
      expect(boxOf(name).height).toBeGreaterThan(oneLine * 1.5);
      expect(boxOf(share).right).toBeLessThanOrEqual(box.right - 14);
      expect(boxOf(fill).width).toBeGreaterThan(40);
    }

    // A phone on its side: no wider than 420px, at the bar's right.
    await ring.click();
    await expect.element(popover).not.toBeInTheDocument();
    await page.viewport(PHONE.height, PHONE.width);
    await ring.click();
    await expect.element(popover).toBeVisible();
    const wide = boxOf(popover);
    expect(wide.width).toBeCloseTo(420, 0);
    expect(wide.right).toBeGreaterThan(PHONE.height - 16);
  });
});
