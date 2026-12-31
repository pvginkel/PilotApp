/**
 * The page's colours and its type are pilot-ui's in each theme, whatever the system's scheme, which the
 * template's own tokens follow (index.css). And the page has the Tailwind classes that pilot-ui's parts alone have.
 */

import { ToastComponent, ToastStack } from 'pilot-ui';
import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { THEME } from '@/lib/look';

for (const { theme, system, ground, words, primary, muted } of [
  { theme: 'dark', system: 'light', ground: 'rgb(3, 7, 17)', words: '210 40% 98%', primary: '213 58% 58%', muted: '215 28% 17%' },
  { theme: 'light', system: 'dark', ground: 'rgb(255, 255, 255)', words: '224 71% 4%', primary: '213 58% 58%', muted: '220 15% 96%' },
] as const) {
  test(`the ${theme} theme’s colours are the library’s where the system’s scheme is ${system}`, async () => {
    await commands.emulateMedia({ colorScheme: system });
    THEME.keep(theme);
    const screen = await render(<button type="button" className="btn btn-primary">Send</button>);
    const { backgroundColor, color } = getComputedStyle(document.body);
    expect({ backgroundColor, color }).toEqual({ backgroundColor: ground, color: cssColour(`hsl(${words})`) });
    const token = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    expect([token('--primary'), token('--muted')]).toEqual([primary, muted]);
    expect(getComputedStyle(screen.getByRole('button').element()).backgroundColor).toBe(cssColour('hsl(var(--primary-strong))'));
  });
}

test('the type is the library’s scale', async () => {
  const screen = await render(<h1 className="text-2xl">Core</h1>);
  expect(getComputedStyle(document.body).fontSize).toBe('15px');
  expect(getComputedStyle(screen.getByRole('heading').element()).fontSize).toBe('20px');
});

// Tailwind reads this file too, so a class written out here would be on the page by it.
test('a toast of the library’s, which has classes that nothing of the page’s has, is drawn with them: 380px wide, 24px from the window’s corner', async () => {
  const screen = await render(
    <ToastStack>
      <ToastComponent toast={{ id: 'rain', type: 'info', message: 'Rain at noon' }} onRemove={() => undefined} exposeInternals={false} data-testid="toast" />
    </ToastStack>,
  );
  const toast = screen.getByTestId('toast');
  await expect.element(toast).toBeVisible();
  const { width, right, bottom } = boxOf(toast);
  expect([width, innerWidth - right, innerHeight - bottom].map(Math.round)).toEqual([380, 24, 24]);
});
