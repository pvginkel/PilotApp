/**
 * A pane's drawn scrollbar (P-269, D5), on a pane of the test's own: the browser's own bar hidden and
 * a drawn one over the pane's right edge, taking none of its width; drawn while the content
 * overflows, shown under the mouse, with the keyboard's focus in the pane, while dragged and for a
 * moment after any scroll; its thumb dragged, its track pressed to page, the wheel over it scrolling
 * the pane; in either theme. That every pane of the app draws its own, and what a finger finds of it
 * on a touch screen, are scrollbar.spec.ts's.
 */

import { useRef } from 'react';
import { describe, expect, test } from 'vitest';
import { commands, userEvent } from 'vitest/browser';
import { ScrollBar } from '@/components/shared/scroll-bar';
import { advance, stopClock } from '@/testing/clock';
import { cssColour } from '@/testing/colours';
import { mount } from '@/testing/mount';

const VIEW = 400;
const CONTENT = 1200;

/** A pane 400px a side in the window's middle, on `content` pixels of lines, a link among them. */
function Pane({ content }: { content: number }) {
  const view = useRef<HTMLDivElement>(null);
  return (
    <div data-testid="box" style={{ position: 'relative', width: VIEW, height: VIEW, margin: '100px auto', display: 'flex', flexDirection: 'column' }}>
      <div ref={view} className="scroll-view" style={{ overflowY: 'auto' }} data-testid="pane">
        <div data-testid="content" style={{ height: content, display: 'flex', flexDirection: 'column', justifyContent: 'flex-end' }}>
          <p>A few lines of the pane</p>
          <a href="#line">One of them</a>
        </div>
      </div>
      <ScrollBar view={view} testId="bar" />
    </div>
  );
}

/** The pane at its end, as a timeline opens, with its bar. */
async function opened(content = CONTENT) {
  const screen = await mount(<Pane content={content} />);
  const [pane, bar, thumb] = ['pane', 'bar', 'bar.thumb'].map((testId) => screen.getByTestId(testId));
  const view = pane.element();
  if (view.scrollHeight > view.clientHeight) {
    // The bar has heard of it, and shows for its moment, once this answers.
    const scrolled = new Promise((done) => view.addEventListener('scroll', done, { once: true }));
    view.scrollTop = view.scrollHeight;
    await scrolled;
  }
  const opacity = () => getComputedStyle(bar.element()).opacity;
  /** The thumb's top and its middle, down the track; and the middle of the strip, across the window. */
  const at = () => {
    const [track, grip] = [bar, thumb].map((each) => each.element().getBoundingClientRect());
    return { x: track.x + track.width / 2, top: grip.y - track.y, middle: grip.y + grip.height / 2, track, grip };
  };
  return { screen, pane, bar, thumb, view, opacity, at };
}

/** The mouse at a place of the window's. */
const mouseTo = (x: number, y: number) => userEvent.pointer({ coords: { x, y } });

/** Until the bar has gone after the scroll that opened the pane. */
const gone = (opacity: () => string) => expect.poll(opacity).toBe('0');

describe('A pane’s drawn scrollbar', () => {
  test('floats over its right edge, taking none of its width, hidden until the mouse is over the pane; its thumb as long as the view is of what scrolls, standing where the view does', async () => {
    const { screen, pane, bar, view, opacity, at } = await opened();
    await expect.element(bar).toBeInTheDocument();
    // The browser's own hidden, with no gutter kept for it.
    expect(getComputedStyle(view).scrollbarWidth).toBe('none');
    expect((view as HTMLElement).offsetWidth - view.clientWidth).toBe(0);
    await gone(opacity);

    const column = () => JSON.stringify(screen.getByTestId('content').element().getBoundingClientRect());
    const rest = column();
    await pane.hover();
    await expect.poll(opacity).toBe('1');
    // Shown, it moves nothing.
    expect(column()).toBe(rest);

    const box = view.getBoundingClientRect();
    const { track, grip } = at();
    expect(track.right).toBeCloseTo(box.right, 0);
    expect(track.y).toBeCloseTo(box.y, 0);
    expect(track.height).toBeCloseTo(VIEW, 0);
    expect(grip.height).toBeCloseTo((VIEW * VIEW) / CONTENT, 0);
    expect(grip.bottom).toBeCloseTo(track.bottom, 0);

    view.scrollTop = 0;
    await expect.poll(() => at().top).toBeCloseTo(0, 0);
    view.scrollTop = (CONTENT - VIEW) / 2;
    await expect.poll(() => at().top).toBeCloseTo((VIEW - VIEW * (VIEW / CONTENT)) / 2, 0);
  });

  test('has a thumb 32px long at the least', async () => {
    const { at } = await opened(100 * VIEW);
    await expect.poll(() => at().grip.height).toBe(32);
  });

  test('is not drawn while the pane does not overflow', async () => {
    const { pane, bar, view } = await opened(VIEW - 100);
    await pane.hover();
    await expect.element(bar).not.toBeVisible();
    expect((view as HTMLElement).offsetWidth - view.clientWidth).toBe(0);
  });

  test('shows for 800 ms after any scroll, the mouse elsewhere', async () => {
    stopClock();
    const { bar, view, opacity } = await opened();
    await advance(800);
    await gone(opacity);

    view.scrollBy({ top: -200 });
    await expect.element(bar).toHaveAttribute('data-scrolled', '');
    await expect.poll(opacity).toBe('1');
    await advance(799);
    await expect.element(bar).toHaveAttribute('data-scrolled', '');
    await advance(1);
    await expect.element(bar).not.toHaveAttribute('data-scrolled');
    await expect.poll(opacity).toBe('0');
  });

  test('shows while the keyboard’s focus is in the pane, whose keys scroll it', async () => {
    const { screen, bar, view, opacity } = await opened();
    // Tab from a line of the pane's: the focus in it from the keyboard.
    await screen.getByText('A few lines of the pane').click();
    await mouseTo(0, 0);
    await gone(opacity);
    await userEvent.tab();
    await expect.element(screen.getByRole('link', { name: 'One of them' })).toHaveFocus();
    await expect.element(bar).not.toHaveAttribute('data-scrolled');
    await expect.poll(opacity).toBe('1');
    const top = view.scrollTop;
    await userEvent.keyboard('{PageUp}');
    await expect.poll(() => view.scrollTop).toBeLessThan(top);
  });

  test('drags with its thumb, pages towards a press on its track, and scrolls the pane under the wheel; its thumb widens under the mouse', async () => {
    const { pane, bar, thumb, view, at } = await opened();
    const most = CONTENT - VIEW;
    const width = () => getComputedStyle(thumb.element()).width;
    await pane.hover();
    await expect.poll(width).toBe('6px');
    await thumb.hover();
    await expect.poll(width).toBe('10px');

    // Dragged 100px up from its middle, in steps.
    const { x, middle, track, grip } = at();
    await userEvent.pointer([
      { coords: { x, y: middle }, keys: '[MouseLeft>]' },
      ...[20, 40, 60, 80, 100].map((by) => ({ coords: { x, y: middle - by } })),
    ]);
    await expect.element(bar).toHaveAttribute('data-dragging', '');
    await userEvent.pointer('[/MouseLeft]');
    await expect.poll(() => view.scrollTop).toBeCloseTo(most - (100 * most) / (track.height - grip.height), -0.5);
    await expect.element(bar).not.toHaveAttribute('data-dragging');
    // Nothing of the pane's got selected on the way.
    expect(getSelection()!.toString()).toBe('');

    // A press over the thumb pages up, one under it down, as far as the pane goes.
    const dragged = view.scrollTop;
    const step = 0.875 * VIEW;
    await userEvent.pointer({ coords: { x, y: at().grip.y - 10 }, keys: '[MouseLeft]' });
    await expect.poll(() => view.scrollTop).toBeCloseTo(dragged - step, -0.5);
    const paged = view.scrollTop;
    await userEvent.pointer({ coords: { x, y: track.bottom - 4 }, keys: '[MouseLeft]' });
    await expect.poll(() => view.scrollTop).toBeCloseTo(Math.min(most, paged + step), -0.5);

    const before = view.scrollTop;
    await bar.wheel({ delta: { y: -120 } });
    await expect.poll(() => view.scrollTop).toBe(before - 120);
  });

  test('draws its thumb in the muted words’ colour in the light and the dark theme, and widens it with no transition under the reduced-motion setting', async () => {
    const { thumb } = await opened();
    const style = () => getComputedStyle(thumb.element());
    const colours: string[] = [];
    for (const theme of ['light', 'dark'] as const) {
      await commands.emulateMedia({ colorScheme: theme });
      const muted = cssColour('hsl(var(--muted-foreground) / 0.45)');
      expect(style().backgroundColor).toBe(muted);
      colours.push(muted);
    }
    expect(colours[0]).not.toBe(colours[1]);

    expect(style().transitionDuration).toBe('0s');
    await commands.emulateMedia({ reducedMotion: 'no-preference' });
    await expect.poll(() => style().transitionDuration).toBe('0.12s');
  });
});
