/** A page with a mouse: the pointer and the keyboard on it, its window and its media. */

import { expect, test } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { onEveryPage } from '../../tests/every-page';

test('the page has a mouse, which hovers', async () => {
  const media = ['hover: hover', 'pointer: fine', 'any-pointer: coarse'];
  expect(media.filter((feature) => matchMedia(`(${feature})`).matches)).toEqual(['hover: hover', 'pointer: fine']);
  const send = (await render(<button type="button">Send</button>)).getByRole('button');
  await send.hover();
  expect(send.element().matches(':hover')).toBe(true);
  await userEvent.unhover(send);
  expect(send.element().matches(':hover')).toBe(false);
});

test('the keyboard’s focus shows as focus-visible, a press of the mouse’s not', async () => {
  const send = (await render(<button type="button">Send</button>)).getByRole('button');
  await userEvent.tab();
  await expect.element(send).toHaveFocus();
  expect(send.element().matches(':focus-visible')).toBe(true);
  (document.activeElement as HTMLElement).blur();
  await send.click();
  await expect.element(send).toHaveFocus();
  expect(send.element().matches(':focus-visible')).toBe(false);
});

test('a window and a scheme are the page’s once the test has asked for them, what listens to them told', async () => {
  const [narrow, dark] = [matchMedia('(max-width: 743px)'), matchMedia('(prefers-color-scheme: dark)')];
  let told: boolean[] = [];
  const tell = ({ matches }: MediaQueryListEvent) => told.push(matches);
  narrow.addEventListener('change', tell);
  dark.addEventListener('change', tell);
  // Asked for once, the page has as often as not heard of it by itself.
  for (let round = 0; round < 5; round++) {
    await page.viewport(390, 844);
    expect({ window: [innerWidth, innerHeight], told }).toEqual({ window: [390, 844], told: [true] });
    await commands.emulateMedia({ colorScheme: 'dark' });
    expect(told).toEqual([true, true]);
    await page.viewport(1280, 720);
    await commands.emulateMedia({ colorScheme: 'light' });
    expect(told).toEqual([true, true, false, false]);
    told = [];
  }
});

test('a window is a desktop’s by its screen until it has another size', async () => {
  await page.viewport(500, 500);
  expect([screen.width, screen.height]).toEqual([500, 500]);
  await commands.desktopScreen();
  expect([innerWidth, innerHeight, screen.width, screen.height]).toEqual([500, 500, 1920, 1080]);
  await page.viewport(390, 844);
  expect([screen.width, screen.height]).toEqual([390, 844]);
});

test('React draws in its strict mode, each component twice', async () => {
  let draws = 0;
  function Drawn() {
    draws += 1;
    return null;
  }
  await render(<Drawn />);
  expect(draws % 2).toBe(0);
});

onEveryPage();
