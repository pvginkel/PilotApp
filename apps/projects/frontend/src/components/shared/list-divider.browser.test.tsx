/**
 * The lists' divider (F175.7), between two columns laid out as the project list's and the centre
 * are: a drag line over the list's right edge, whose rule turns the primary while it is pointed at,
 * dragged or focused, which, dragged or moved 16 px a press by ← and → while it has the focus, sets
 * the lists' width in pixels from 240 px to half the window; a width held in for want of room kept as
 * it was. That both lists stand at the one width, which a reload keeps, and that the narrow width's
 * drawer and a phone have no divider are list-width.spec.ts's.
 */

import { useState } from 'react';
import { describe, expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { ListDivider } from '@/components/shared/list-divider';
import { usePageListWidth } from '@/hooks/use-list-width';
import { browserState, rememberInBrowser } from '@/lib/browser-state';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';

/** The frame's columns off a phone (desk-frame.tsx), which takes the lists' width to the page. */
function Columns() {
  const [columns, setColumns] = useState<HTMLDivElement | null>(null);
  usePageListWidth();
  return (
    <div ref={setColumns} className="app" style={{ height: 800 }}>
      <nav className="tabs" data-testid="list" />
      <ListDivider columns={columns} testId="divider" />
      <main className="centre" data-testid="beside" />
    </div>
  );
}

/** The columns in a window `wide` pixels wide, the list at `width`. */
async function drawn(wide: number, width: number) {
  await page.viewport(wide, 800);
  rememberInBrowser({ listWidth: width });
  const screen = await mount(<Columns />);
  const divider = screen.getByTestId('divider');
  const box = (testId: string) => screen.getByTestId(testId).element().getBoundingClientRect();
  return {
    divider,
    box,
    focus: () => (divider.element() as HTMLElement).focus(),
    width: () => box('list').width,
    now: (value: number) => expect.element(divider).toHaveAttribute('aria-valuenow', String(value)),
    /** The colour of the divider's rule, its `::after`. */
    rule: () => getComputedStyle(divider.element(), '::after').backgroundColor,
    /** Drags the divider by `by` pixels with the mouse, letting it go unless told not to. */
    drag: async (by: number, letGo = true) => {
      const { x, width: across } = box('divider');
      const from = x + across / 2;
      await userEvent.pointer([
        { coords: { x: from, y: 400 }, keys: '[MouseLeft>]' },
        { coords: { x: from + by / 2, y: 400 } },
        { coords: { x: from + by, y: 400 } },
      ]);
      if (letGo) await userEvent.pointer('[/MouseLeft]');
    },
  };
}

/** The mouse in the middle of what stands beside the list. */
const mouseAway = () => userEvent.pointer({ coords: { x: 900, y: 400 } });

describe('The lists’ divider', () => {
  test('stands over the list’s right edge, taking no room, its rule the primary while pointed at, dragged or focused', async () => {
    const { divider, box, focus, width, now, rule, drag } = await drawn(1600, 300);
    const primary = cssColour('hsl(var(--primary))');

    await expect.element(divider).toHaveAttribute('role', 'separator');
    await expect.element(divider).toHaveAccessibleName('The list’s width');
    await now(300);
    await expect.element(divider).toHaveAttribute('aria-valuemin', '240');
    await expect.element(divider).toHaveAttribute('aria-valuemax', '800');

    // Its own rule on the list's edge, what stands beside it where it would without a divider.
    const [list, line, beside] = ['list', 'divider', 'beside'].map(box);
    expect(list.width).toBe(300);
    expect(line.x).toBe(list.right - 3);
    expect(line.width).toBe(8);
    expect(line.height).toBe(list.height);
    expect(beside.x).toBe(list.right);

    const rest = rule();
    expect(rest).not.toBe(primary);
    await divider.hover();
    expect(rule()).toBe(primary);
    await mouseAway();
    expect(rule()).toBe(rest);

    // Dragged, the list and what stands beside it follow as it goes, and the width is kept where it is let go.
    await drag(60, false);
    await expect.element(divider).toHaveAttribute('data-dragging', '');
    expect(rule()).toBe(primary);
    await expect.poll(width).toBe(360);
    expect(box('beside').x).toBe(360);
    expect(browserState().listWidth).toBe(300);
    await userEvent.pointer('[/MouseLeft]');
    await expect.element(divider).not.toHaveAttribute('data-dragging');
    await now(360);
    expect(browserState().listWidth).toBe(360);
    expect(document.documentElement.style.getPropertyValue('--tabs')).toBe('360px');
    expect(width()).toBe(360);

    await mouseAway();
    expect(rule()).toBe(rest);
    focus();
    await userEvent.keyboard('{ArrowRight}{ArrowLeft}');
    await expect.element(divider).toHaveFocus();
    expect(rule()).toBe(primary);
  });

  test('sets the width from 240 px to half the window, the arrow keys moving it 16 px a press', async () => {
    const { focus, width, now, drag } = await drawn(1600, 360);
    focus();
    await userEvent.keyboard('{ArrowRight}');
    await now(376);
    await userEvent.keyboard('{ArrowLeft}{ArrowLeft}');
    await now(344);
    expect(width()).toBe(344);

    await drag(-200);
    await now(240);
    expect(width()).toBe(240);
    await userEvent.keyboard('{ArrowLeft}');
    await now(240);
    await drag(700);
    await now(800);
    expect(width()).toBe(800);
    await userEvent.keyboard('{ArrowRight}');
    await now(800);
    await drag(-440);
    await now(360);
  });

  test('stands from 240 px to half the window at every width off a phone, a width held in for want of room kept as it was', async () => {
    const { divider, focus, width, now, drag } = await drawn(1200, 600);
    await now(600);
    await expect.element(divider).toHaveAttribute('aria-valuemax', '600');
    expect(width()).toBe(600);

    // Held in to half a narrower window; a press that moves nothing keeps nothing.
    await page.viewport(1000, 800);
    await now(500);
    await expect.element(divider).toHaveAttribute('aria-valuemax', '500');
    expect(width()).toBe(500);
    await drag(0);
    expect(browserState().listWidth).toBe(600);
    await page.viewport(1300, 800);
    await now(600);
    expect(width()).toBe(600);

    // A press of a key from the width held in keeps the one it moves to.
    await page.viewport(1000, 800);
    await now(500);
    focus();
    await userEvent.keyboard('{ArrowLeft}');
    await now(484);
    await page.viewport(1300, 800);
    await now(484);
  });
});
