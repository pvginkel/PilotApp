/**
 * How a popover closes (F3, F2.7): on a press outside it, on Esc and on its button, a press inside it
 * leaving it open, and that it is its caller's to open; where it stands, at the page's size and at another,
 * and as a page that is hidden is shown; and its look in both themes. That a closing press does nothing else is use-dismiss.browser.test.tsx's.
 */

import type { CSSProperties } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { commands, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { Popover } from './popover';
import { boxOf } from './testing/boxes';
import { cssColour } from './testing/colours';
import { hidePage, showPage } from './testing/hiding';
import { zoomPage } from './zoom';

test('A popover closes on a press outside it, on Esc and on its button', async () => {
  const screen = await render(
    <div>
      <h1>Camping</h1>
      <Popover
        label="The plan"
        className="steps"
        testId="plan"
        trigger={({ open, toggle }) => (
          <button type="button" className="btn" aria-expanded={open} onClick={toggle}>
            Step a
          </button>
        )}
      >
        <h3>The steps</h3>
      </Popover>
    </div>,
  );
  const button = screen.getByRole('button', { name: 'Step a' });
  const pop = screen.getByRole('dialog', { name: 'The plan' });
  const open = async () => {
    await button.click();
    await expect.element(pop).toBeVisible();
    await expect.element(button).toHaveAttribute('aria-expanded', 'true');
  };
  const closed = async () => {
    await expect.element(pop).not.toBeInTheDocument();
    await expect.element(button).toHaveAttribute('aria-expanded', 'false');
  };
  await closed();

  await open();
  await screen.getByText('The steps').click();
  await expect.element(pop).toBeVisible();
  await screen.getByText('Camping').click();
  await closed();

  await open();
  await userEvent.keyboard('{Escape}');
  await closed();

  await open();
  await button.click();
  await closed();
});

test('one that its caller opens tells it of each open and close asked, and stays as it is given', async () => {
  const asked = vi.fn();
  const ui = (open: boolean) => (
    <Popover label="The map" className="map" testId="map" open={open} onOpenChange={asked} trigger={({ toggle }) => <button type="button" onClick={toggle}>Map</button>}>
      {(close) => <button type="button" onClick={close}>Fold</button>}
    </Popover>
  );
  const screen = await render(ui(false));
  await screen.getByRole('button', { name: 'Map' }).click();
  expect(asked.mock.calls).toEqual([[true]]);
  await expect.element(screen.getByTestId('map')).not.toBeInTheDocument();
  await screen.rerender(ui(true));
  await screen.getByRole('button', { name: 'Fold' }).click();
  expect(asked.mock.calls).toEqual([[true], [false]]);
  await expect.element(screen.getByTestId('map')).toBeVisible();
});

/** A popover of `width` by `height` in the page's pixels, opened from a button at `at` in the window; `fromLeft`, it drops from the button's left edge. */
async function openedAt(at: CSSProperties, [width, height]: [number, number], fromLeft = false) {
  const onOpened = vi.fn();
  const screen = await render(
    <div style={{ position: 'fixed', ...at }}>
      {fromLeft && <style>{'.map { left: 0; right: auto; }'}</style>}
      <Popover label="The map" className="map" testId="map" onOpened={onOpened} trigger={({ toggle }) => <button type="button" className="btn" onClick={toggle}>Map</button>}>
        <div style={{ width, height }}>A map</div>
      </Popover>
    </div>,
  );
  const button = screen.getByRole('button', { name: 'Map' });
  await button.click();
  const body = screen.getByTestId('map.body').element();
  expect(onOpened.mock.calls).toEqual([[body]]);
  const stood = { pop: boxOf(screen.getByTestId('map')), button: boxOf(button), scrolls: [body.clientHeight, body.scrollHeight] };
  await screen.unmount();
  return stood;
}

describe.each([1, 33 / 30])('On a page at a zoom of %f it stands', (zoom) => {
  const near = (length: number) => length * zoom;

  test('6px under its button, its right edge the button’s, as high as what it holds', async () => {
    zoomPage(zoom);
    const { pop, button, scrolls } = await openedAt({ top: 40, right: 200 }, [240, 100]);
    expect(pop.top - button.bottom).toBeCloseTo(near(6), 0);
    expect(pop.right).toBeCloseTo(button.right, 0);
    expect(scrolls).toEqual([120, 120]);
  });

  test('12px short of the window’s foot, scrolling past that', async () => {
    zoomPage(zoom);
    const { pop, scrolls } = await openedAt({ top: 40, right: 200 }, [240, 2000]);
    expect(innerHeight - pop.bottom).toBeCloseTo(near(12), 0);
    expect(scrolls[1]).toBe(2020);
    expect(scrolls[0]).toBeLessThan(700);
  });

  test('over its button where it doesn’t fit under it and has more room there', async () => {
    zoomPage(zoom);
    const { pop, button } = await openedAt({ bottom: 40, right: 200 }, [240, 300]);
    expect(button.top - pop.bottom).toBeCloseTo(near(6), 0);
    expect(pop.height).toBeGreaterThan(near(300));
  });

  test('12px inside the window where it would run past its left edge or its right one', async () => {
    zoomPage(zoom);
    const left = await openedAt({ top: 40, left: 20 }, [400, 100]);
    expect(left.pop.left).toBeCloseTo(near(12), 0);
    const right = await openedAt({ top: 40, right: 20 }, [400, 100], true);
    expect(innerWidth - right.pop.right).toBeCloseTo(near(12), 0);
  });
});

describe('In a page hidden and shown again', () => {
  const told = vi.fn();
  /** A popover too high for the window under its button near the window's right edge, its caller's to open. */
  const map = (open: boolean) => (
    <div style={{ position: 'fixed', top: 40, right: 20 }}>
      <style>{'.map { left: 0; right: auto; }'}</style>
      <Popover label="The map" className="map" testId="map" open={open} onOpenChange={() => {}} onOpened={told} trigger={() => <button type="button" className="btn">Map</button>}>
        <div style={{ width: 240, height: 2000 }}>A map</div>
      </Popover>
    </div>
  );

  test('one opened meanwhile is placed as the page is shown, as in a page in sight, and tells it then', async () => {
    const screen = await render(map(true));
    const pop = screen.getByTestId('map');
    const stood = boxOf(pop);
    expect([innerHeight - stood.bottom, innerWidth - stood.right]).toEqual([expect.closeTo(12, 0), expect.closeTo(12, 0)]);
    await screen.rerender(map(false));
    told.mockClear();

    await hidePage();
    await screen.rerender(map(true));
    expect(told).not.toHaveBeenCalled();
    await showPage();
    expect(boxOf(pop)).toEqual(stood);
    expect(told.mock.calls).toEqual([[screen.getByTestId('map.body').element()]]);

    // One that is open stands as it was, and tells nothing again.
    await hidePage();
    await showPage();
    expect(boxOf(pop)).toEqual(stood);
    expect(told).toHaveBeenCalledOnce();
  });

  test('one opened and closed again meanwhile never tells it', async () => {
    const screen = await render(map(false));
    told.mockClear();
    await hidePage();
    await screen.rerender(map(true));
    await screen.rerender(map(false));
    await showPage();
    expect(screen.getByTestId('map').query()).toBeNull();
    expect(told).not.toHaveBeenCalled();
  });
});

test.each(['light', 'dark'] as const)('in the %s theme it stands on the page’s ground, a heading in it a size down and muted', async (theme) => {
  await commands.emulateMedia({ colorScheme: theme });
  const screen = await render(
    <Popover label="The map" className="map" testId="map" open onOpenChange={() => {}} trigger={() => <button type="button">Map</button>}>
      <h3>North</h3>
    </Popover>,
  );
  await expect.element(screen.getByTestId('map')).toHaveStyle({ backgroundColor: cssColour('hsl(var(--background))'), color: cssColour('hsl(var(--foreground))'), borderTopColor: cssColour('hsl(var(--border))') });
  await expect.element(screen.getByRole('heading', { name: 'North' })).toHaveStyle({ fontSize: '13.5px', fontWeight: '600', color: cssColour('hsl(var(--muted-foreground))') });
});
