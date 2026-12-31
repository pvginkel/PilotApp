/**
 * The page's own parts under a modal dialog of an app's (dimmed.tsx): as dark as a dialog of the page's own makes them, in
 * both themes, off a phone and on one, while the app's frame stands over the layer; and what a press on it does. That it
 * comes and goes with the app's dialog is tests/shell/wants.spec.ts's.
 */

import { Dialog } from 'pilot-ui';
import { FILLED, fromTheWindow } from 'pilot-ui/testing/boxes';
import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { HomeHead, TopBar } from '@/components/shell/bars';
import { Dimmed } from '@/components/shell/dimmed';
import { WindowFrame } from '@/components/shell/window-frame';
import { SIZE, THEME } from '@/lib/look';

const avatar = (
  <button type="button" className="avatar-btn">
    <span className="avatar">AE</span>
  </button>
);

/** The page with its bar over an app's frame, which has the focus. */
function drawn({ phone = false, onPress }: { phone?: boolean; onPress?: () => void }) {
  return (
    <WindowFrame>
      <div className="own-part">{phone ? <HomeHead menu={avatar} /> : <TopBar menu={avatar} />}</div>
      <main className="screen">
        <iframe title="Harbour" className="app-frame" srcDoc="<button autofocus>Stay</button>" />
      </main>
      {onPress && <Dimmed onPress={onPress} />}
    </WindowFrame>
  );
}

test.each([
  { where: 'off a phone', width: 1280, phone: false },
  { where: 'on a phone', width: 390, phone: true },
])('the layer fills the window $where, is the one that a dialog of the page’s own has, and lies over the bar and under the frame', async ({ width, phone }) => {
  await page.viewport(width, 800);
  const { rerender, getByTestId } = await render(drawn({ phone, onPress: () => undefined }));
  const layer = getByTestId('shell.dimmed');
  for (const step of [0, 4]) {
    SIZE.keep(step);
    expect(fromTheWindow(layer)).toEqual(FILLED);
    const at = (x: number, y: number) => document.elementFromPoint(x, y)!;
    expect([at(30, 20), at(width - 30, 20)]).toEqual([layer.element(), layer.element()]);
    expect(at(width / 2, 400).tagName).toBe('IFRAME');
  }
  const shade = ({ backgroundColor }: CSSStyleDeclaration) => backgroundColor;
  const [light, dark] = (['light', 'dark'] as const).map((theme) => {
    THEME.keep(theme);
    return shade(getComputedStyle(layer.element()));
  });
  await rerender(
    <Dialog title="Reef" onClose={() => undefined} testId="dialog">
      <button type="button">Stay</button>
    </Dialog>,
  );
  const own = getByTestId('dialog.backdrop');
  THEME.keep('light');
  expect(shade(getComputedStyle(own.element()))).toBe(light);
  THEME.keep('dark');
  expect(shade(getComputedStyle(own.element()))).toBe(dark);
  expect(light).toMatch(/^rgba\(0, 0, 0, 0\.\d+\)$/);
});

test('a press on it is one beside the dialog, reaches nothing under it, and takes the focus from nobody', async () => {
  const pressed = vi.fn();
  const { getByTestId, getByTitle } = await render(drawn({ onPress: pressed }));
  const frame = getByTitle('Harbour').element() as HTMLIFrameElement;
  await expect.poll(() => frame.contentDocument?.querySelector('button')).toBeTruthy();
  frame.contentDocument!.querySelector('button')!.focus();
  expect(document.activeElement).toBe(frame);

  await userEvent.click(getByTestId('shell.dimmed'), { position: { x: innerWidth - 36, y: 28 } });
  expect(pressed).toHaveBeenCalledOnce();
  expect(document.activeElement).toBe(frame);
  // The other button's press closes no dialog.
  await userEvent.click(getByTestId('shell.dimmed'), { position: { x: 30, y: 20 }, button: 'right' });
  expect(pressed).toHaveBeenCalledOnce();
});
