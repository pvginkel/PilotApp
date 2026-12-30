/**
 * The usage ring's popover (F196.3, F196.4), on the app's plain popover surface: a press on the ring
 * opens it, and the ring again, a press outside, which does nothing else, or Esc closes it. It holds
 * the plan's limits, a line each with its name, when it resets and its share over its bar, which takes
 * the ring's amber and red, then the week by product; one the app has no words for under the usage
 * endpoint's own name; before any figures none; a stale reading's under their age. An open one follows
 * the figures. On a phone it spans the page under the head. What may be pre-approved at its foot is
 * usage-ahead.browser.test.tsx's, its place in Esc's order src/lib/keys.browser.test.tsx's, what of
 * the endpoint's answer there is to draw the backend's suite's, and the figures coming to an open one
 * tests/shell/usage-popover.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import type { Usage } from '@/hooks/use-usage';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { cssColour } from 'pilot-ui/testing/colours';
import { usageLimit, usageOf, WholeHomeHead, WholeTopBar } from '@/testing/heads';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

const PHONE = { width: 390, height: 844 };
/** A phone's zoom until a step is picked, 107 %. */
const ZOOM = 32 / 30;
/** The colours of a limit's bar: under 75%, from there and from 90%. */
const PRIMARY = 'hsl(var(--primary))';
const AMBER = 'hsl(32 90% 52%)';
const RED = 'hsl(4 72% 58%)';

/** Ten in the morning in Amsterdam, on Tuesday 20 October 2026. */
const MORNING = '2026-10-20T08:00:00Z';

type Screen = Awaited<ReturnType<typeof mount>>;

/** The ring and its popover as a screen draws them, by their parts. */
function partsOf(screen: Screen) {
  const popover = screen.getByTestId('shell.usage.popover');
  const limits = popover.getByTestId('shell.usage.limit');
  const products = popover.getByTestId('shell.usage.product');
  return {
    ring: screen.getByTestId('shell.usage'),
    popover,
    heading: popover.getByTestId('shell.usage.limits.heading'),
    none: popover.getByTestId('shell.usage.none'),
    limits,
    names: popover.getByTestId('shell.usage.limit.name'),
    resets: popover.getByTestId('shell.usage.limit.resets'),
    shares: popover.getByTestId('shell.usage.limit.share'),
    limitBars: limits.getByTestId('shell.usage.bar'),
    byProduct: popover.getByTestId('shell.usage.products'),
    products,
    productNames: popover.getByTestId('shell.usage.product.name'),
    productShares: popover.getByTestId('shell.usage.product.share'),
    productBars: products.getByTestId('shell.usage.bar'),
    ahead: popover.getByTestId('shell.usage.ahead'),
  };
}

const topBar = (usage: Usage) => (
  <>
    <ShellKeys />
    <WholeTopBar usage={usage} />
  </>
);

/** The popover opened from the top bar's ring, on that morning; `show` draws the next usage in it. */
async function opened(usage: Usage) {
  stopClock(MORNING);
  const screen = await mount(topBar(usage), { at: '/profile' });
  const parts = partsOf(screen);
  await parts.ring.click();
  await expect.element(parts.popover).toBeVisible();
  return { ...parts, screen, show: (next: Usage) => screen.rerender(topBar(next)) };
}

/** Each bar's colour, and how far it is filled, in per cent of its width as it is laid out. */
const fills = (bars: Locator) =>
  bars.elements().map((bar) => {
    const own = bar.firstElementChild!;
    return [getComputedStyle(own).backgroundColor, Math.round((own.getBoundingClientRect().width / bar.getBoundingClientRect().width) * 100)];
  });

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
    const screen = await mount(topBar(usageOf()), { at: '/profile' });
    const { ring, popover, heading } = partsOf(screen);
    await expect.element(ring).toHaveAttribute('aria-expanded', 'false');
    await ring.click();
    await expect.element(ring).toHaveAttribute('aria-expanded', 'true');
    await expect.element(popover).toBeVisible();
    expect(getComputedStyle(popover.element()).backgroundColor).toBe(cssColour('hsl(var(--background))'));
    const [own, box] = [ring, popover].map(boxOf);
    expect(box.y).toBeCloseTo(own.bottom + 10, 0);
    expect(box.right).toBeCloseTo(own.right, 0);
    // A press in it is no press outside.
    await heading.click();
    await expect.element(popover).toBeVisible();

    await ring.click();
    await expect.element(popover).not.toBeInTheDocument();
    await expect.element(ring).toHaveAttribute('aria-expanded', 'false');

    // The dashboard's tab takes no press while it closes the popover; the next one goes there.
    const [projects, dashboard] = ['projects', 'dashboard'].map((name) => screen.getByTestId(`shell.screens.${name}`));
    await ring.click();
    await dashboard.click();
    await expect.element(popover).not.toBeInTheDocument();
    await expect.element(projects).toHaveAttribute('aria-current', 'page');
    await dashboard.click();
    await expect.element(dashboard).toHaveAttribute('aria-current', 'page');

    await ring.click();
    await expect.element(popover).toBeVisible();
    await userEvent.keyboard('{Escape}');
    await expect.element(popover).not.toBeInTheDocument();
  });

  test('has a limit the app has no words for as a line like the others, under the endpoint’s own name for it, or with none as another limit', async () => {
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

  test('spans the page under the home’s head on a phone, 8px in from each side, 420px at most, a long name wrapping beside its share', async () => {
    await page.viewport(PHONE.width, PHONE.height);
    const beside = vi.fn();
    const usage = usageOf({
      limits: [usageLimit({ share: 0.4 }), usageLimit({ kind: 'other', name: 'a_limit_whose_name_is_longer_than_its_line_has_room_for', share: 0.5 })],
      products: [{ name: 'A workbench whose name is longer than its row has room for', share: 1 }],
    });
    const screen = await mount(
      <div className="home">
        <WholeHomeHead usage={usage} />
        <button type="button" onClick={beside} style={{ marginTop: 500 }}>
          Beside it
        </button>
      </div>,
    );
    const { ring, popover, names, shares, limitBars, productNames, productShares, productBars } = partsOf(screen);
    await ring.click();
    await expect.element(popover).toBeVisible();
    const [box, head] = [popover, screen.getByTestId('shell.home-head')].map(boxOf);
    expect(box.x).toBeCloseTo(8 * ZOOM, 0);
    expect(box.width).toBeCloseTo(PHONE.width - 16 * ZOOM, 0);
    expect(box.y).toBeCloseTo(head.bottom + 6 * ZOOM, 0);
    const oneLine = boxOf(names.nth(0)).height;
    for (const { name, share, bar } of [
      { name: names.nth(1), share: shares.nth(1), bar: limitBars.nth(1) },
      { name: productNames, share: productShares, bar: productBars },
    ]) {
      expect(boxOf(name).height).toBeGreaterThan(oneLine * 1.5);
      expect(boxOf(share).right).toBeLessThanOrEqual(box.right - 14 * ZOOM);
      expect(boxOf(bar).width).toBeGreaterThan(40);
    }

    // A press outside it closes it and does nothing else; the ring's own too.
    const button = screen.getByRole('button', { name: 'Beside it' });
    await button.click();
    await expect.element(popover).not.toBeInTheDocument();
    expect(beside).not.toHaveBeenCalled();
    await ring.click();
    await expect.element(popover).toBeVisible();
    await ring.click();
    await expect.element(popover).not.toBeInTheDocument();

    // A phone on its side: no wider than 420px, at the head's right.
    await page.viewport(PHONE.height, PHONE.width);
    await ring.click();
    await expect.element(popover).toBeVisible();
    const wide = boxOf(popover);
    expect(wide.width).toBeCloseTo(420 * ZOOM, 0);
    expect(wide.right).toBeGreaterThan(PHONE.height - 16 * ZOOM);
  });
});
