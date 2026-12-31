/** The page's frame, which fills the window at every step of the UI's size, off a phone and on one, with no scroll and no gap. */

import { FILLED, fromTheWindow } from 'pilot-ui/testing/boxes';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { WindowFrame } from '@/components/shell/window-frame';
import { SIZE } from '@/lib/look';

test.each([
  { where: 'off a phone', width: 1280, height: 720 },
  { where: 'on a phone', width: 390, height: 844 },
])('the page’s frame fills the window at every step $where', async ({ width, height }) => {
  await page.viewport(width, height);
  const screen = await render(
    <WindowFrame>
      <div style={{ height: 4000, flexShrink: 0 }}>More than the window holds</div>
    </WindowFrame>,
  );
  for (const [step, zoom] of [29 / 30, 1, 31 / 30, 32 / 30, 33 / 30].entries()) {
    SIZE.keep(step);
    expect(Number(document.documentElement.style.zoom)).toBeCloseTo(zoom, 5);
    expect(fromTheWindow(screen.getByTestId('app-shell.root'))).toEqual(FILLED);
  }
});
