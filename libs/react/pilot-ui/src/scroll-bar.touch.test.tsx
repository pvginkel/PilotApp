/**
 * A pane's drawn scrollbar as a finger finds it (P-378 §18), on a pane over a phone's window: shown
 * under a finger's scroll and taking no touch, until the mouse has it back; and in a page that is hidden
 * and shown again.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { opened } from '../tests/pane';
import { BAR_PRESS } from './scroll-bar';
import { boxOf } from './testing/boxes';
import { advance, stopClock } from './testing/clock';
import { hidePage, showPage } from './testing/hiding';
import { pan, tap } from './testing/touch';

/** How long the bar shows after a scroll, in milliseconds. */
const SHOWN = 800;

/** A pane over the whole of a phone's window, some three times as tall within, at its end, its bar gone after the scroll there. */
async function onPhone() {
  stopClock();
  await page.viewport(390, 844);
  const at = await opened(2400, { position: 'fixed', inset: 0, width: 'auto', height: 'auto', margin: 0 });
  await advance(SHOWN);
  await expect.poll(at.opacity).toBe('0');
  const pressed = vi.fn();
  at.view.addEventListener(BAR_PRESS, pressed);
  /** A finger's tap on the pane's text. */
  const tapText = () => {
    const { x, y, height } = boxOf(at.screen.getByText('A few lines of the pane'));
    return tap({ x: x + 4, y: y + height / 2 });
  };
  /** The pane at its middle, by a script, and a place of the bar's track above its thumb. */
  const toMiddle = async () => {
    const middle = Math.round((at.view.scrollHeight - at.view.clientHeight) / 2);
    at.view.scrollTop = middle;
    await expect.element(at.bar).toHaveAttribute('data-scrolled', '');
    await expect.poll(() => at.at().top).toBeGreaterThan(80);
    const { x, track, grip } = at.at();
    return { middle, above: { x, y: (track.y + grip.y) / 2 }, track };
  };
  return { ...at, pressed, tapText, toMiddle };
}

describe('On a phone, a pane’s drawn scrollbar', () => {
  test('is out of a finger’s way before any touch, and shows on its scroll alone, never under a tap', async () => {
    const { bar, view, opacity, tapText } = await onPhone();
    // By the coarse pointer alone: no touch has been heard.
    await expect.element(bar).toHaveAttribute('data-touch', '');

    await tapText();
    await expect.element(bar).not.toHaveAttribute('data-scrolled');
    expect(opacity()).toBe('0');

    const top = view.scrollTop;
    await pan({ x: 100, y: 300 }, { x: 0, y: 300 });
    await expect.poll(() => view.scrollTop).toBeLessThan(top);
    await expect.element(bar).toHaveAttribute('data-scrolled', '');
    await expect.poll(opacity).toBe('1');
  });

  test('takes no touch: a finger on its thumb pans the pane, and a tap on its track or a swipe in from the window’s edge neither pages nor drags, just after a scroll or at rest', async () => {
    const { bar, view, opacity, at, pressed, toMiddle } = await onPhone();
    const { middle: still, above, track } = await toMiddle();

    for (const shown of [true, false]) {
      if (!shown) await advance(SHOWN);
      await expect.poll(opacity).toBe(shown ? '1' : '0');
      await tap(above);
      await pan({ x: track.right - 1, y: above.y }, { x: -120, y: 0 });
      expect(view.scrollTop).toBeCloseTo(still, 0);
    }

    // The bar shown again, a finger moves its thumb up: towards the end, where a drag would scroll it back.
    view.scrollBy({ top: -1 });
    await expect.element(bar).toHaveAttribute('data-scrolled', '');
    await pan({ x: at().x, y: at().middle }, { x: 0, y: -60 });
    await expect.poll(() => view.scrollTop).toBeGreaterThan(still);
    expect(pressed).not.toHaveBeenCalled();
  });

  test('is the mouse’s once that moves, a press on its track paging, and a finger’s no more, the first touch after it ignored', async () => {
    const { bar, view, pressed, tapText, toMiddle } = await onPhone();
    await tapText();
    const { middle, above, track } = await toMiddle();
    await expect.element(bar).toHaveAttribute('data-touch', '');

    await userEvent.pointer({ coords: above });
    await expect.element(bar).not.toHaveAttribute('data-touch');
    await userEvent.pointer({ coords: above, keys: '[MouseLeft]' });
    await expect.poll(() => view.scrollTop).toBeLessThan(middle - 100);
    expect(pressed).toHaveBeenCalledTimes(1);

    const paged = view.scrollTop;
    await tap({ x: above.x, y: track.bottom - 20 });
    await expect.element(bar).toHaveAttribute('data-touch', '');
    expect(view.scrollTop).toBe(paged);
    expect(pressed).toHaveBeenCalledTimes(1);
  });

  test('stands where a finger panned the pane to, in a page that is hidden and shown again', async () => {
    const { bar, view, at } = await onPhone();
    const top = view.scrollTop;
    await pan({ x: 100, y: 300 }, { x: 0, y: 300 });
    await hidePage();
    // What the hiding had it do in a frame is done past the next one.
    await new Promise((drawn) => requestAnimationFrame(drawn));
    expect(bar.element().hasAttribute('hidden')).toBe(false);
    await showPage();

    expect(view.scrollTop).toBeLessThan(top);
    const { top: down, track } = at();
    expect(down).toBeCloseTo((view.scrollTop / view.scrollHeight) * track.height, 0);
    await expect.element(bar).toHaveAttribute('data-touch', '');
  });
});
