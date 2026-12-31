/**
 * The clear layer over the apps' frames (clear-layer.tsx; D475): there while something of the page's own is open, over
 * the frame and under that, and a press on it closes that and is over before the app hears of any. What a finger's does
 * is clear-layer.touch.test.tsx's.
 */

import { useState } from 'react';
import { Menu } from 'pilot-ui';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { HomeHead, TopBar } from '@/components/shell/bars';
import { ClearLayer } from '@/components/shell/clear-layer';
import { KeysList } from '@/components/shell/keys-list';
import { WindowFrame } from '@/components/shell/window-frame';
import { AppPage, insideOf } from '@/testing/app-page';

/** The bar with a menu and a button for the list of keys, over an app's frame. */
function Page({ phone = false }: { phone?: boolean }) {
  const [keys, setKeys] = useState(false);
  const menu = (
    <>
      <button type="button" onClick={() => setKeys(true)}>
        Keys
      </button>
      <Menu
        label="Profile"
        testId="menu"
        trigger={({ toggle }) => (
          <button type="button" onClick={toggle}>
            AE
          </button>
        )}
      >
        Ada Example
      </Menu>
    </>
  );
  return (
    <WindowFrame>
      <div className="own-part">{phone ? <HomeHead menu={menu} /> : <TopBar menu={menu} />}</div>
      <main className="screen">
        <AppPage />
        <ClearLayer />
      </main>
      {keys && <KeysList onClose={() => setKeys(false)} />}
    </WindowFrame>
  );
}

async function drawn({ phone = false } = {}) {
  if (phone) await page.viewport(390, 800);
  const screen = await render(<Page phone={phone} />);
  return {
    screen,
    avatar: screen.getByRole('button', { name: 'AE' }),
    menu: screen.getByTestId('menu'),
    layer: screen.getByTestId('shell.clear-layer'),
    frame: screen.getByTitle('Harbour'),
    app: await insideOf(screen.getByTitle('Harbour')),
  };
}

test.each([{ phone: false }, { phone: true }])('it covers the frame while a menu is open, which lies over it, on a phone: $phone', async ({ phone }) => {
  const { avatar, menu, layer, frame } = await drawn({ phone });
  await expect.element(layer).not.toBeInTheDocument();
  await avatar.click();
  await expect.element(menu).toBeVisible();
  const box = frame.element().getBoundingClientRect();
  expect(layer.element().getBoundingClientRect()).toEqual(box);
  expect(document.elementFromPoint(box.x + 20, box.y + 200)).toBe(layer.element());
  const over = menu.element().getBoundingClientRect();
  expect(over.bottom).toBeGreaterThan(box.top);
  expect(document.elementFromPoint(over.x + 12, over.bottom - 8)).toBe(menu.element());
  await avatar.click();
  await expect.element(layer).not.toBeInTheDocument();
});

test('a press on it closes the menu and does nothing else, and the next one is the app’s', async () => {
  const { avatar, menu, layer, frame, app } = await drawn();
  await avatar.click();
  await layer.click();
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(layer).not.toBeInTheDocument();
  expect(app.heard).toEqual([]);
  await frame.click();
  expect(app.heard).toEqual(['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click']);
});

test('one that has no click, as the right button’s, is no more the app’s, and the layer goes a moment later', async () => {
  const { avatar, menu, layer, app } = await drawn();
  await avatar.click();
  await expect.element(menu).toBeVisible();
  stopClock();
  await layer.click({ button: 'right' });
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(layer).toBeInTheDocument();
  await advance(500);
  await expect.element(layer).not.toBeInTheDocument();
  expect(app.heard).toEqual([]);
});

test('a press beside a dialog of the page’s own, which closes as the press begins too, reaches no app under it', async () => {
  const { screen, layer, app } = await drawn();
  await screen.getByRole('button', { name: 'Keys' }).click();
  const list = screen.getByTestId('shell.keys');
  await expect.element(list).toBeVisible();
  await userEvent.click(screen.getByTestId('shell.keys.backdrop'), { position: { x: 200, y: 600 } });
  await expect.element(list).not.toBeInTheDocument();
  await expect.element(layer).not.toBeInTheDocument();
  expect(app.heard).toEqual([]);
});
