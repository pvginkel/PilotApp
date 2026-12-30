/** The page's zoom (zoom.ts), in the two units that a page measures in under it, and a length of a viewport unit. */

import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { boxOf } from './testing/boxes';
import { cssPx, pageZoom, zoomPage } from './zoom';

test('every length follows it, and a measure of the window’s is the page’s length again by cssPx', async () => {
  const box = (await render(<p style={{ width: 150, height: 'calc(100vh / var(--zoom))' }}>Tent</p>)).getByText('Tent');
  for (const zoom of [1, 29 / 30, 33 / 30, 1]) {
    zoomPage(zoom);
    expect(pageZoom()).toBe(zoom);
    const { width, height } = boxOf(box);
    expect(width).toBeCloseTo(150 * zoom, 1);
    expect(cssPx(150 * zoom)).toBe(150);
    // The window's height, whatever the zoom.
    expect(height).toBeCloseTo(innerHeight, 0);
  }
});

test('a page that sets none has its lengths as they are', async () => {
  document.documentElement.removeAttribute('style');
  const box = (await render(<p style={{ height: 'calc(100vh / var(--zoom))' }}>Tent</p>)).getByText('Tent');
  expect(boxOf(box).height).toBe(innerHeight);
});
