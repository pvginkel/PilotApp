/**
 * The theme's lines (P-6): on Dark the dividers at 26 % and a field's edge, a token of its own, at 36 %,
 * on Light both at 91 %; the side panel's head draws the one and the composer's box the other. That a
 * theme follows the system is src/lib/theme.browser.test.tsx's, and that one is picked
 * tests/shell/theme.spec.ts's. And the page has the Tailwind classes that pilot-ui's parts alone have.
 */

import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { ToastComponent, ToastStack } from 'pilot-ui';
import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';

for (const [theme, border, input] of [
  ['dark', '216 28% 26%', '216 24% 36%'],
  ['light', '220 13% 91%', '220 13% 91%'],
] as const) {
  test(`The ${theme} theme draws the dividers in ${border} and a field’s edge, a token of its own, in ${input}`, async () => {
    await commands.emulateMedia({ colorScheme: theme });
    const screen = await mount(
      <aside className="panel">
        <div className="panel-head" data-testid="head" />
        <div className="composer-box" data-testid="box" />
      </aside>,
    );
    const token = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    expect([token('--border'), token('--input')]).toEqual([border, input]);
    expect(getComputedStyle(screen.getByTestId('head').element()).borderBottomColor).toBe(cssColour(`hsl(${border})`));
    expect(getComputedStyle(screen.getByTestId('box').element()).borderTopColor).toBe(cssColour(`hsl(${input})`));
  });
}

// Tailwind reads this file too, so a class written out here would be on the page by it.
test('A toast of the library’s, which has classes that nothing of the app’s has, is drawn with them: 380px wide, 24px from the window’s corner', async () => {
  const screen = await mount(
    <ToastStack>
      <ToastComponent toast={{ id: 'rain', type: 'info', message: 'Rain at noon' }} onRemove={() => undefined} exposeInternals={false} data-testid="toast" />
    </ToastStack>,
  );
  const toast = screen.getByTestId('toast');
  await expect.element(toast).toBeVisible();
  const { width, right, bottom } = boxOf(toast);
  expect([width, innerWidth - right, innerHeight - bottom].map(Math.round)).toEqual([380, 24, 24]);
});
