/** What a test on a touch screen can lean on, shown on the app's own pieces: what its media read, a tap, a pan and the mouse, which the page has too; and what holds on every page. */

import { describe, expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { onEveryPage } from '@/testing/every-page';
import { mount } from '@/testing/mount';
import { pan, tap } from 'pilot-ui/testing/touch';

test('the page reads a finger for its pointer and no hover, in a desktop’s window and a phone’s', async () => {
  const media = ['hover: none', 'pointer: coarse', 'any-hover: hover', 'any-pointer: fine'];
  const read = () => media.filter((feature) => matchMedia(`(${feature})`).matches);
  expect(read()).toEqual(['hover: none', 'pointer: coarse']);
  await page.viewport(390, 844);
  expect(read()).toEqual(['hover: none', 'pointer: coarse']);
});

describe('A finger', () => {
  test('taps: a click of a touch’s, over once it answers; the mouse clicks beside it', async () => {
    const onClick = vi.fn((event: React.MouseEvent) => (event.nativeEvent as PointerEvent).pointerType);
    const screen = await mount(<button type="button" className="btn" onClick={onClick}>Send</button>);
    const send = screen.getByRole('button', { name: 'Send' });
    const { x, y } = boxOf(send);

    await tap({ x: x + 4, y: y + 4 });
    expect(onClick.mock.results.map(({ value }) => value)).toEqual(['touch']);
    expect(send.element().matches(':active')).toBe(false);
    await send.click();
    expect(onClick.mock.results.map(({ value }) => value)).toEqual(['touch', 'mouse']);
  });

  test('pans what scrolls under it, by as far as it goes, and clicks nothing', async () => {
    const onClick = vi.fn();
    const screen = await mount(
      <div data-testid="pane" style={{ height: 400, overflowY: 'auto' }} onClick={onClick}>
        <div style={{ height: 4000 }}>A few lines</div>
      </div>,
    );
    const pane = screen.getByTestId('pane').element();
    await pan({ x: 100, y: 300 }, { x: 0, y: -200 });
    await expect.poll(() => pane.scrollTop).toBeGreaterThan(150);
    expect(onClick).not.toHaveBeenCalled();
  });
});

onEveryPage();
