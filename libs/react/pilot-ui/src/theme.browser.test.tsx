/** What Tailwind has of the theme: its variants, the colours by their names, the radius and the type scale. */

import { expect, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { cssColour } from './testing/colours';

test('a class that a test alone names is drawn by nothing, so that a part’s own are seen to be found', async () => {
  const line = (await render(<p className="tracking-[0.3em]">Tent</p>)).getByText('Tent');
  await expect.element(line).toHaveStyle({ letterSpacing: 'normal' });
});

test('the type scale is six sizes, in Tailwind’s names', async () => {
  const names = ['xs', 'sm', 'base', 'lg', 'xl', '2xl'];
  const screen = await render(names.map((name) => <p key={name} className={`text-${name}`}>Tent</p>));
  const sizes = screen.getByText('Tent').elements().map((line) => getComputedStyle(line).fontSize);
  expect(sizes).toEqual(['12px', '13.5px', '15px', '16px', '17.5px', '20px']);
});

test('a colour, a border’s and a radius go by the theme', async () => {
  const screen = await render(['rounded-sm', 'rounded-md', 'rounded-lg'].map((name) => <p key={name} className={`border bg-primary-strong ${name}`}>Tent</p>));
  const lines = () => screen.getByText('Tent').elements().map((line) => getComputedStyle(line));
  expect(lines().map(({ borderRadius }) => borderRadius)).toEqual(['4px', '6px', '8px']);
  const drawn = async (colorScheme: 'light' | 'dark') => {
    await commands.emulateMedia({ colorScheme });
    const [{ backgroundColor, borderTopColor }] = lines();
    expect([backgroundColor, borderTopColor]).toEqual([cssColour('hsl(var(--primary-strong))'), cssColour('hsl(var(--border))')]);
    return [backgroundColor, borderTopColor];
  };
  const light = await drawn('light');
  const dark = await drawn('dark');
  for (const at of [0, 1]) expect(dark[at]).not.toBe(light[at]);
});

test('`dark:` follows the page’s theme, over the system’s', async () => {
  const line = (await render(<p className="dark:invisible">Tent</p>)).getByText('Tent');
  await expect.element(line).toBeVisible();
  document.documentElement.dataset.theme = 'dark';
  await expect.element(line).not.toBeVisible();
  await commands.emulateMedia({ colorScheme: 'dark' });
  document.documentElement.dataset.theme = 'light';
  await expect.element(line).toBeVisible();
});

test.each([
  { which: 'of 390 by 844', size: [390, 844], phone: true },
  { which: 'of 844 by 390, a phone on its side,', size: [844, 390], phone: true },
  { which: 'under 744px wide on a desktop’s screen', size: [743, 720], desktop: true, phone: true },
  { which: 'of 744px on a desktop’s screen', size: [744, 720], desktop: true, phone: false },
  { which: 'under 600px high on a desktop’s screen', size: [1280, 500], desktop: true, phone: false },
])('a window $which is a phone’s: $phone, by `phone:` and by `off-phone:`', async ({ size: [width, height], desktop, phone }) => {
  const screen = await render(
    <>
      <p className="phone:invisible">Off a phone</p>
      <p className="off-phone:invisible">On a phone</p>
    </>,
  );
  await page.viewport(width, height);
  if (desktop) await commands.desktopScreen();
  await expect.poll(() => screen.css('p').elements().map((line) => getComputedStyle(line).visibility)).toEqual(phone ? ['hidden', 'visible'] : ['visible', 'hidden']);
});
