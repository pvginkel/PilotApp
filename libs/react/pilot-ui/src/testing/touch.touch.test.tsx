/** A page with a touch screen: what its media read, and a finger on it. */

import type { MouseEvent } from 'react';
import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { onEveryPage } from '../../tests/every-page';
import { pan, tap, tapOn } from './touch';

test('the page reads a finger for its pointer and no hover, in a desktop’s window and a phone’s', async () => {
  const media = ['hover: none', 'pointer: coarse', 'any-hover: hover', 'any-pointer: fine'];
  const read = () => media.filter((feature) => matchMedia(`(${feature})`).matches);
  expect(read()).toEqual(['hover: none', 'pointer: coarse']);
  await page.viewport(390, 844);
  expect(read()).toEqual(['hover: none', 'pointer: coarse']);
});

test('a finger taps: a click of a touch’s, over once it answers; the mouse clicks beside it', async () => {
  const onClick = vi.fn((event: MouseEvent) => (event.nativeEvent as PointerEvent).pointerType);
  const screen = await render(<button type="button" onClick={onClick} style={{ position: 'fixed', left: 40, top: 20, width: 80, height: 40 }}>Send</button>);
  const send = screen.getByRole('button', { name: 'Send' });

  await tapOn(send);
  await tap({ x: 44, y: 24 });
  expect(onClick.mock.results.map(({ value }) => value)).toEqual(['touch', 'touch']);
  expect(send.element().matches(':active')).toBe(false);
  await send.click();
  expect(onClick.mock.results.map(({ value }) => value)).toEqual(['touch', 'touch', 'mouse']);
});

test('a finger pans what scrolls under it, by as far as it goes, and clicks nothing', async () => {
  const onClick = vi.fn();
  const screen = await render(
    <div data-testid="pane" style={{ height: 400, overflowY: 'auto' }} onClick={onClick}>
      <div style={{ height: 4000 }}>A few lines</div>
    </div>,
  );
  const pane = screen.getByTestId('pane').element();
  await pan({ x: 100, y: 300 }, { x: 0, y: -200 });
  await expect.poll(() => pane.scrollTop).toBeGreaterThan(150);
  expect(onClick).not.toHaveBeenCalled();
});

onEveryPage();
