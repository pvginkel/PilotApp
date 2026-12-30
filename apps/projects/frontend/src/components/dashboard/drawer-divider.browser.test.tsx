/**
 * The divider between the main area and the drawer (drawer-divider.tsx; F165.1): the drawer half the window
 * until it is dragged or moved by the arrow keys, then a share of the window the browser keeps, no narrower
 * than 360 px and leaving 440 px to the main area, a width held in for want of room kept as it was; the
 * chart at the width it leaves; what opens in the main area kept in its sight, and closed by Esc before the
 * drawer; the pointer followed at 110 %, by the divider and by the chart's crosshair; and the width in a
 * page that is hidden and shown again.
 */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { FilterPickerBody, ScopeBody } from '@/components/dashboard/scope';
import { readState } from '@/lib/dashboard/state';
import { boxOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { ViewOn } from '@/testing/dash';
import { answered, answerOf, row, WORDS } from '@/testing/dashboard';
import { dragLine, useDrawerSlots } from '@/testing/drawer';
import { mount } from '@/testing/mount';
import { pickSize } from '@/testing/size';

const ROWS = answerOf([answered('cost.sum', 'Cost')], [row('b1', 'Bikes', [1.18]), row('r1', 'Recipes', [1.11])]);

const nothing = () => null;

/** A view by project with its drawer open until it is closed, `chip` over its rows where given, and what + Filter opens. */
function View({ chip = '' }: { chip?: string }) {
  const [open, setOpen] = useState(true);
  const slots = useDrawerSlots(open ? <p>The items</p> : null, { onClose: () => setOpen(false) });
  const state = readState(`t=all&by=project&m=cost.sum${chip}&col=none&d=items`);
  const scope = (
    <ScopeBody
      state={state}
      label={() => 'Recipes to keep'}
      words={WORDS}
      onState={() => undefined}
      pane={nothing}
      threshold={nothing}
      picker={(picker) => <FilterPickerBody {...picker} pane={nothing} />}
      quickFilters={nothing}
    />
  );
  return (
    <ViewOn state={state} answer={ROWS} scope={scope} {...slots} />
  );
}

const now = (divider: Locator, width: number) => expect.element(divider).toHaveAttribute('aria-valuenow', String(width));

test('The drawer is half the window until its divider is dragged or moved by the arrow keys, then a share of the window, kept; the chart draws at the width it leaves', async () => {
  await page.viewport(1600, 800);
  const screen = await mount(<View />);
  const [divider, drawer, chart] = ['drawer.divider', 'drawer', 'rows'].map((part) => screen.getByTestId(`dashboard.${part}`));
  await now(divider, 800);
  expect(boxOf(drawer).width).toBeCloseTo(800, 0);
  await expect.element(chart).toBeVisible();
  const was = boxOf(chart).width;

  await dragLine(divider, 200);
  await now(divider, 600);
  expect(boxOf(drawer).width).toBeCloseTo(600, 0);
  await expect.poll(() => boxOf(chart).width).toBeCloseTo(was + 200, 0);
  (divider.element() as HTMLElement).focus();
  await userEvent.keyboard('{ArrowLeft}');
  await now(divider, 616);
  await userEvent.keyboard('{ArrowRight}');
  await now(divider, 600);

  await screen.unmount();
  const again = await mount(<View />);
  await now(again.getByTestId('dashboard.drawer.divider'), 600);
  // Three eighths of another window.
  await page.viewport(1200, 800);
  await now(again.getByTestId('dashboard.drawer.divider'), 450);
});

test('The drawer is no narrower than 360 px and leaves 440 px to the main area, one held in for want of room staying kept; what opens beside it stays in the main area’s sight, and Esc closes that first', async () => {
  await page.viewport(1600, 800);
  const screen = await mount(<View chip="&c=project:r1" />);
  const [divider, drawer] = ['drawer.divider', 'drawer'].map((part) => screen.getByTestId(`dashboard.${part}`));
  await now(divider, 800);
  await dragLine(divider, 700);
  await now(divider, 360);
  await expect.element(divider).toHaveAttribute('aria-valuemin', '360');
  await dragLine(divider, -1000);
  await now(divider, 1160);
  const main = boxOf(screen.getByTestId('dashboard.main'));
  expect(main.width).toBeCloseTo(440, 0);

  // The picker's button stands too near the main area's end for the picker to open under it.
  const addFilter = screen.getByTestId('dashboard.add-filter');
  expect(main.right - boxOf(addFilter).left).toBeLessThan(200);
  await addFilter.click();
  const picker = screen.getByTestId('dashboard.filter.picker');
  await expect.element(picker).toBeVisible();
  expect(boxOf(picker).left).toBeGreaterThanOrEqual(main.left);
  expect(boxOf(picker).right).toBeLessThanOrEqual(main.right);
  await userEvent.keyboard('{Escape}');
  await expect.element(picker).not.toBeInTheDocument();
  await expect.element(drawer).toBeVisible();

  await page.viewport(1000, 800);
  await now(divider, 560);
  await page.viewport(1600, 800);
  await now(divider, 1160);
  await userEvent.keyboard('{Escape}');
  await expect.element(drawer).not.toBeInTheDocument();
});

test('The drawer’s divider follows the pointer at 110 % too, the chart’s crosshair with it', async () => {
  await page.viewport(1600, 800);
  pickSize(4);
  const screen = await mount(<View />);
  const divider = screen.getByTestId('dashboard.drawer.divider');
  await expect.element(divider).toHaveAttribute('aria-valuenow');
  const before = boxOf(divider);
  expect(before.left + before.width / 2).toBeCloseTo(800, -1);

  await dragLine(divider, 150, false);
  await expect.poll(() => Math.abs(boxOf(divider).left - before.left - 150)).toBeLessThanOrEqual(1);
  const held = boxOf(divider).left;
  await userEvent.pointer('[/MouseLeft]');
  expect(boxOf(divider).left).toBeCloseTo(held, 0);

  const bar = boxOf(screen.getByTestId('dashboard.row').first().css('.bseg').first());
  const at = bar.left + bar.width / 2;
  await userEvent.pointer([{ coords: { x: at, y: bar.top + bar.height / 2 } }]);
  const cross = screen.getByTestId('dashboard.cross').css('line').first();
  await expect.element(cross).toBeInTheDocument();
  const { left, width } = boxOf(cross);
  expect(Math.abs(left + width / 2 - at)).toBeLessThanOrEqual(1);
});

test('In a page hidden and shown again the drawer has the width it had, or what another window gives it, and one that opened meanwhile its own', async () => {
  await page.viewport(1600, 800);
  const screen = await mount(<View />);
  const [divider, drawer] = ['drawer.divider', 'drawer'].map((part) => screen.getByTestId(`dashboard.${part}`));
  const styled = () => (drawer.element() as HTMLElement).style.width;
  await now(divider, 800);
  await dragLine(divider, 200);
  await now(divider, 600);

  await hidePage();
  await screen.rerender(<View chip="&c=project:r1" />);
  expect([divider.element().getAttribute('aria-valuenow'), styled()]).toEqual(['600', '600px']);
  await page.viewport(1200, 800);
  await showPage();
  await now(divider, 450);
  expect(boxOf(drawer).width).toBeCloseTo(450, 0);
  await screen.unmount();

  await hidePage();
  await mount(<View />);
  // No width at all, and not the least, while there is no room to tell it by.
  expect([divider.element().getAttribute('aria-valuenow'), styled()]).toEqual([null, '']);
  await showPage();
  await now(divider, 450);
});
