/**
 * The page's frame, which fills the window at every step of the UI's size, off a phone and on one, with no scroll and
 * no gap; and what has the size: each part of the page's own and what stands over it, and no frame of an app's.
 */

import { Dialog } from 'pilot-ui';
import { boxOf, FILLED, fromTheWindow } from 'pilot-ui/testing/boxes';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { AuthForbidden } from '@/components/auth/auth-screens';
import { WindowFrame } from '@/components/shell/window-frame';
import { SIZE } from '@/lib/look';

const STEPS = [29 / 30, 1, 31 / 30, 32 / 30, 33 / 30];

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
  for (const step of STEPS.keys()) {
    SIZE.keep(step);
    expect(fromTheWindow(screen.getByTestId('app-shell.root'))).toEqual(FILLED);
  }
});

test('each part of the page’s own has the UI’s size, a dialog over it too, and an app’s frame is as the window is', async () => {
  const screen = await render(
    <WindowFrame>
      <div style={{ height: 40 }} data-testid="bar" />
      <main className="screen">
        <iframe title="Harbour" className="app-frame" />
        <div className="own-screen">
          <div style={{ height: 40 }} data-testid="own" />
        </div>
      </main>
      <Dialog title="Reef" onClose={() => undefined} testId="dialog">
        <div style={{ height: 40 }} data-testid="asks" />
      </Dialog>
    </WindowFrame>,
  );
  const frame = screen.getByTitle('Harbour');
  for (const [step, zoom] of STEPS.entries()) {
    SIZE.keep(step);
    for (const part of ['bar', 'own', 'asks']) expect(boxOf(screen.getByTestId(part)).height, part).toBeCloseTo(40 * zoom, 1);
    expect(fromTheWindow(screen.getByTestId('dialog.backdrop'))).toEqual(FILLED);
    const inside = (frame.element() as HTMLIFrameElement).contentWindow!;
    expect(inside.innerWidth).toBe(innerWidth);
    expect(boxOf(frame)).toMatchObject({ x: 0, width: innerWidth, bottom: innerHeight });
  }
});

test('a screen in the page’s place fills the window at every step', async () => {
  const screen = await render(
    <WindowFrame>
      <AuthForbidden onLogout={() => undefined} />
    </WindowFrame>,
  );
  for (const step of STEPS.keys()) {
    SIZE.keep(step);
    expect(fromTheWindow(screen.getByTestId('auth.gate.forbidden'))).toEqual(FILLED);
  }
});
