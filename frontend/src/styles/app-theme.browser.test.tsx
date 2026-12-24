/**
 * The theme's lines (P-6): on Dark the dividers at 26 % and a field's edge, a token of its own, at 36 %,
 * on Light both at 91 %; the side panel's head draws the one and the composer's box the other. That a
 * theme follows the system and is picked is tests/shell/theme.spec.ts's.
 */

import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { cssColour } from '@/testing/colours';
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
    await expect.poll(() => document.documentElement.dataset.theme).toBe(theme);
    const token = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    expect([token('--border'), token('--input')]).toEqual([border, input]);
    expect(getComputedStyle(screen.getByTestId('head').element()).borderBottomColor).toBe(cssColour(`hsl(${border})`));
    expect(getComputedStyle(screen.getByTestId('box').element()).borderTopColor).toBe(cssColour(`hsl(${input})`));
  });
}
