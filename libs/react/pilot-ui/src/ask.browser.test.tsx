/**
 * The one question for every act that asks first (F67.1; ui-conventions.md, "One question for every act
 * that asks first"), on a button of the test's own: a popover under the button, centred on it and 9px off
 * it, a triangle on its edge pointing at the button's middle, kept 8px inside the window and over the
 * button where the room under it is short, moving with the button as the window is resized; white in the
 * light theme and a step lighter than the page in the dark; the button keeping its hover's look while it
 * asks. While it stands a clear layer lies over the page
 * under it: a press there drops the question, the focus back on its button, and reaches nothing
 * else, the page does not scroll under the wheel, nothing under the pointer shows its hover, and a
 * swipe on it scrolls nothing; its button leaving the sight drops it, moving no focus, and the whole page
 * hidden and shown again does not. On a phone
 * a tap outside it only dismisses it. A question in words has them over its buttons, and while its act is on
 * its way nothing drops it but its button gone.
 */

import type { CSSProperties, ReactNode } from 'react';
import { Square } from 'lucide-react';
import { describe, expect, onTestFinished, test, vi } from 'vitest';
import { commands, page, userEvent, type Locator } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { AskPop } from './ask';
import { cn } from './cn';
import { advance, stopClock } from './testing/clock';
import { cssColour } from './testing/colours';
import { hidePage, showPage } from './testing/hiding';
import { tap } from './testing/touch';
import { useAsk } from './use-ask';
import { pageZoom, zoomPage } from './zoom';

/** The zoom that the test of a phone has its page at: a length of the page's in the window's pixels. */
const PHONE_ZOOM = 32 / 30;

/** A button that asks before it stops, as its callers draw one. */
function Stop() {
  const ask = useAsk();
  const { anchor } = ask;
  return (
    <>
      <button ref={anchor} type="button" className={cn('btn btn-ghost btn-sm', ask.open && 'asking')} {...ask.trigger}>
        Stop
      </button>
      <AskPop ask={ask} label="Stop" icon={Square} tone="danger" title="Stops the work" pending={false} onAct={() => {}} testId="ask" />
    </>
  );
}

/** The question on a button in the middle of a line, `around` beside it; `at` places the line in the window. */
async function asking({ at, around }: { at?: CSSProperties; around?: ReactNode } = {}) {
  const screen = await render(
    <div style={{ display: 'flex', justifyContent: 'center', gap: 8, padding: '100px 0 0', ...at }}>
      {around}
      <Stop />
    </div>,
  );
  return {
    screen,
    stop: screen.getByRole('button', { name: 'Stop' }).first(),
    ask: page.getByTestId('ask'),
    cancel: page.getByTestId('ask.cancel'),
    layer: page.getByTestId('ask.layer'),
  };
}

/** Where the question stands against its button, in the window's pixels. */
function placed(pop: Locator, button: Locator) {
  const [box, anchor] = [pop, button].map((each) => each.element().getBoundingClientRect());
  const tip = getComputedStyle(pop.element(), '::before');
  // The pointer's place in the popover is the page's, which the page's zoom takes to the window's.
  return {
    pop: { left: box.left, right: box.right, top: box.top, bottom: box.bottom, middle: box.left + box.width / 2 },
    button: { top: anchor.top, bottom: anchor.bottom, middle: anchor.left + anchor.width / 2 },
    /** The middle of the pointer along the popover's edge, and whether it stands on its foot. */
    pointer: box.left + (pop.element().clientLeft + parseFloat(tip.left) + parseFloat(tip.width) / 2) * pageZoom(),
    above: pop.element().classList.contains('above'),
  };
}

const backgroundOf = (locator: Locator) => getComputedStyle(locator.element()).backgroundColor;

/** The clicks that reach the page's document from here on. */
function heardClicks() {
  const heard = vi.fn();
  document.addEventListener('click', heard);
  onTestFinished(() => document.removeEventListener('click', heard));
  return heard;
}

describe('The one question', () => {
  test('opens under its button, centred on it and 9px off it, its pointer at the button’s middle; the button keeps its hover’s look while it asks; a resize moves it with the button', async () => {
    const { stop, ask, cancel } = await asking();
    const rest = backgroundOf(stop);

    await stop.click();
    await expect.element(ask).toBeVisible();
    await expect.element(ask).toHaveAttribute('role', 'dialog');
    await expect.element(stop).toHaveAttribute('aria-haspopup', 'dialog');
    let at = placed(ask, stop);
    expect(at.above).toBe(false);
    expect(at.pop.top - at.button.bottom).toBeCloseTo(9, 0);
    expect(at.pop.middle).toBeCloseTo(at.button.middle, 0);
    expect(at.pointer).toBeCloseTo(at.button.middle, 0);
    // The mouse is on the layer now, not on the button, which keeps the accent all the same.
    expect(stop.element().matches(':hover')).toBe(false);
    const accent = cssColour('hsl(var(--accent))');
    expect(backgroundOf(stop)).toBe(accent);
    expect(rest).not.toBe(accent);

    const before = at.button.middle;
    await page.viewport(1040, 720);
    await expect.poll(() => placed(ask, stop).pop.middle - placed(ask, stop).button.middle).toBeCloseTo(0, 0);
    at = placed(ask, stop);
    expect(at.button.middle).toBeCloseTo(before - 120, 0);
    expect(at.pop.top - at.button.bottom).toBeCloseTo(9, 0);
    expect(at.pointer).toBeCloseTo(at.button.middle, 0);

    await cancel.click();
    await expect.poll(() => backgroundOf(stop)).toBe(rest);
  });

  test('stands over its button where the room under it is short, its pointer on its foot', async () => {
    const { stop, ask } = await asking({ at: { height: '100vh', alignItems: 'flex-end', padding: '0 0 30px' } });

    await stop.click();
    const at = placed(ask, stop);
    expect(at.above).toBe(true);
    expect(at.button.top - at.pop.bottom).toBeCloseTo(9, 0);
    expect(at.pop.middle).toBeCloseTo(at.button.middle, 0);
    expect(at.pointer).toBeCloseTo(at.button.middle, 0);
    expect(getComputedStyle(ask.element(), '::before').bottom).toBe('-6px');
  });

  test('takes a press outside it alone: a link or a button under it does nothing, the click reaches nothing, and the question drops, the focus back on its button', async () => {
    const pressed = vi.fn();
    const { screen, stop, ask } = await asking({
      around: (
        <>
          <a href="#map">Map</a>
          <button type="button" className="btn btn-sm" onClick={pressed}>
            Menu
          </button>
        </>
      ),
    });
    const address = location.href;
    const heard = heardClicks();

    // A link and a button beside the one that asks, and the page's empty foot.
    for (const press of [
      () => screen.getByRole('link', { name: 'Map' }).click({ force: true }),
      () => screen.getByRole('button', { name: 'Menu' }).click({ force: true }),
      () => userEvent.pointer({ coords: { x: 2, y: 718 }, keys: '[MouseLeft]' }),
    ]) {
      await stop.click();
      await expect.element(ask).toBeVisible();
      heard.mockClear();
      await press();
      await expect.element(ask).not.toBeInTheDocument();
      await expect.element(stop).toHaveFocus();
      expect(heard).not.toHaveBeenCalled();
      expect(location.href).toBe(address);
      expect(pressed).not.toHaveBeenCalled();
    }

    // With no question up, the button hears its press.
    await screen.getByRole('button', { name: 'Menu' }).click();
    expect(heard).toHaveBeenCalledOnce();
    expect(pressed).toHaveBeenCalledOnce();
  });

  describe('in a pane that scrolls', () => {
    /** The button at the foot of a pane scrolled to its end, a ghost button beside it. */
    async function atTheEnd() {
      const screen = await render(
        <div data-testid="pane" style={{ height: 520, overflowY: 'auto' }}>
          <div style={{ height: 1400 }} />
          <div style={{ display: 'flex', gap: 8, padding: '0 40px 80px' }}>
            <Stop />
            <button type="button" className="btn btn-ghost btn-sm">
              Map
            </button>
          </div>
        </div>,
      );
      const pane = screen.getByTestId('pane');
      pane.element().scrollTop = pane.element().scrollHeight;
      return {
        pane,
        stop: screen.getByRole('button', { name: 'Stop' }).first(),
        map: screen.getByRole('button', { name: 'Map' }),
        ask: page.getByTestId('ask'),
        cancel: page.getByTestId('ask.cancel'),
        layer: page.getByTestId('ask.layer'),
      };
    }

    test('holds the page still while it stands: the wheel scrolls nothing, nothing under the pointer shows its hover, and a swipe on the layer would scroll nothing', async () => {
      const { pane, stop, map, ask, cancel, layer } = await atTheEnd();
      const before = pane.element().scrollTop;
      expect(before).toBeGreaterThan(400);

      await stop.click();
      expect(getComputedStyle(layer.element()).touchAction).toBe('none');
      // Cancelled, whatever would scroll under the layer.
      const cancelled = vi.fn((event: WheelEvent) => event.defaultPrevented);
      window.addEventListener('wheel', cancelled);
      onTestFinished(() => window.removeEventListener('wheel', cancelled));
      await layer.wheel({ delta: { y: -400 } });
      await expect.poll(() => cancelled.mock.results.map(({ value }) => value as boolean)).toEqual([true]);
      await expect.element(ask).toBeVisible();
      expect(pane.element().scrollTop).toBe(before);

      // The other button at rest, muted; under the pointer, with no question, its hover's colour.
      const colour = () => getComputedStyle(map.element()).color;
      const muted = colour();
      await map.hover({ force: true });
      expect(colour()).toBe(muted);

      await cancel.click();
      await map.hover();
      await expect.poll(colour).not.toBe(muted);
      await pane.wheel({ delta: { y: -400 } });
      await expect.poll(() => pane.element().scrollTop).toBe(before - 400);
      expect(cancelled).toHaveLastReturnedWith(false);
    });

    test('drops when its button leaves the sight, moving no focus', async () => {
      const { pane, stop, ask, cancel } = await atTheEnd();

      await stop.click();
      await expect.element(cancel).toHaveFocus();
      pane.element().scrollTop = 0;
      await expect.element(ask).not.toBeInTheDocument();
      expect(stop.element()).not.toBe(document.activeElement);
    });

    test('drops when the pane its button stands in is hidden alone', async () => {
      const { pane, stop, ask } = await atTheEnd();

      await stop.click();
      await expect.element(ask).toBeVisible();
      (pane.element() as HTMLElement).hidden = true;
      await expect.element(ask).not.toBeInTheDocument();
    });
  });

  test('stands under its button in a page hidden and shown again, the window another meanwhile, and drops as before', async () => {
    const { stop, ask, cancel } = await asking();
    await stop.click();
    const stood = placed(ask, stop);

    await hidePage();
    expect(ask.query()).not.toBeNull();
    await showPage();
    expect(placed(ask, stop)).toEqual(stood);

    await hidePage();
    await page.viewport(1040, 720);
    await showPage();
    const at = placed(ask, stop);
    expect(at.button.middle).toBeCloseTo(stood.button.middle - 120, 0);
    expect(at.pop.middle).toBeCloseTo(at.button.middle, 0);
    expect(at.pointer).toBeCloseTo(at.button.middle, 0);
    expect(at.pop.top - at.button.bottom).toBeCloseTo(9, 0);

    await cancel.click();
    await expect.element(ask).not.toBeInTheDocument();
  });

  test('is white in the light theme and a step lighter than the page in the dark, its pointer in its colour', async () => {
    const { stop, ask } = await asking();
    await stop.click();
    for (const [scheme, colour] of [
      ['light', 'rgb(255, 255, 255)'],
      ['dark', cssColour('hsl(217 32% 12%)')],
    ] as const) {
      await commands.emulateMedia({ colorScheme: scheme });
      expect(backgroundOf(ask)).toBe(colour);
      expect(getComputedStyle(ask.element(), '::before').backgroundColor).toBe(colour);
    }
  });
});

test('On a phone the one question is kept 8px inside the window, its pointer at its button’s middle; a tap outside it only dismisses it', async () => {
  // Held sideways, the button that asks at the end of its line.
  await page.viewport(844, 390);
  zoomPage(PHONE_ZOOM);
  const { screen, stop, ask, cancel } = await asking({ at: { justifyContent: 'flex-end', padding: '100px 12px 0' }, around: <a href="#map">Map</a> });
  const middleOf = (locator: Locator) => {
    const box = locator.element().getBoundingClientRect();
    return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  };
  const address = location.href;

  await tap(middleOf(stop));
  await expect.element(cancel).toHaveFocus();
  const at = placed(ask, stop);
  expect(844 - at.pop.right).toBeCloseTo(8 * PHONE_ZOOM, 0);
  expect(at.pop.middle).toBeLessThan(at.button.middle - 2);
  expect(at.pointer).toBeCloseTo(at.button.middle, 0);

  // The link under the layer.
  const heard = heardClicks();
  await tap(middleOf(screen.getByRole('link', { name: 'Map' })));
  await expect.element(ask).not.toBeInTheDocument();
  await expect.element(stop).toHaveFocus();
  expect(location.href).toBe(address);
  expect(heard).not.toHaveBeenCalled();
});

test('one in words has its head and its lines over its buttons; while its act is on its way no press and no Esc drops it, and its button gone does', async () => {
  stopClock();
  const [acted, away] = [vi.fn(), vi.fn()];
  function Strike({ pending, gone = false }: { pending: boolean; gone?: boolean }) {
    const ask = useAsk();
    const { anchor } = ask;
    return (
      <div style={{ padding: 100 }}>
        {!gone && (
          <button ref={anchor} type="button" className="btn" {...ask.trigger}>
            Camp
          </button>
        )}
        <AskPop
          ask={ask}
          label="Strike"
          icon={Square}
          tone="primary"
          title="Strikes the camp"
          head="Strike the camp?"
          lines={['The tents come down.', 'It rains.']}
          pending={pending}
          onAct={acted}
          onPressAway={away}
          testId="ask"
        />
      </div>
    );
  }
  const screen = await render(<Strike pending={false} />);
  await screen.getByRole('button', { name: 'Camp' }).click();
  const [ask, yes, cancel, layer] = ['ask', 'ask.yes', 'ask.cancel', 'ask.layer'].map((id) => page.getByTestId(id));
  await expect.element(page.getByTestId('ask.head')).toHaveTextContent('Strike the camp?');
  expect(page.getByTestId('ask.line').elements().map((line) => line.textContent)).toEqual(['The tents come down.', 'It rains.']);
  expect(ask.element().getBoundingClientRect().width).toBeLessThanOrEqual(400);
  await expect.element(yes).toHaveAttribute('title', 'Strikes the camp');
  await yes.click();
  expect(acted.mock.calls).toEqual([[yes.element()]]);

  await screen.rerender(<Strike pending />);
  await advance(333);
  await expect.element(yes.css('.spinner')).toBeInTheDocument();
  await expect.element(cancel).toBeDisabled();
  await layer.click({ position: { x: 2, y: 2 } });
  await userEvent.keyboard('{Escape}');
  await expect.element(ask).toBeVisible();
  expect(away).not.toHaveBeenCalled();

  await screen.rerender(<Strike pending={false} />);
  await layer.click({ position: { x: 2, y: 2 } });
  await expect.element(ask).not.toBeInTheDocument();
  expect(away).toHaveBeenCalledOnce();

  await screen.getByRole('button', { name: 'Camp' }).click();
  await screen.rerender(<Strike pending gone />);
  await expect.element(ask).not.toBeInTheDocument();
});
