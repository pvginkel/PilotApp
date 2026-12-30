/**
 * The one type scale of the page, the desktop's, and the size the page stands at until a step is
 * picked, 100 % off a phone and 107 % on one, where the body reads 16 px. The slider that picks one is
 * src/components/shell/size-slider.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { browserState } from '@/lib/browser-state';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';

/** The type scale, xs to 2xl. */
const SCALE = ['12px', '13.5px', '15px', '16px', '17.5px', '20px'];

const scale = () => ['xs', 'sm', 'base', 'lg', 'xl', '2xl'].map((size) => getComputedStyle(document.documentElement).getPropertyValue(`--text-${size}`).trim());

test('has one type scale, the desktop’s, which a phone takes at 107 %, its body reading 16 px; a window that crosses the phone’s query takes the other default', async () => {
  const screen = await mount(<div style={{ height: 'var(--text-base)' }} data-testid="line" />);
  for (const { width, height, zoom, body } of [
    { width: 390, height: 844, zoom: 32 / 30, body: 16 },
    { width: 1280, height: 800, zoom: 1, body: 15 },
    { width: 390, height: 844, zoom: 32 / 30, body: 16 },
  ]) {
    await page.viewport(width, height);
    const { style } = document.documentElement;
    expect(Number(style.zoom)).toBeCloseTo(zoom, 5);
    expect(Number(style.getPropertyValue('--zoom'))).toBeCloseTo(zoom, 6);
    expect(scale()).toEqual(SCALE);
    // In the window's pixels.
    expect(boxOf(screen.getByTestId('line')).height).toBeCloseTo(body, 1);
  }
  expect(browserState().size).toBeNull();
});
