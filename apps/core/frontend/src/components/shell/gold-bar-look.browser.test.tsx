/**
 * The gold bar's look (F125): off a phone a badge in the buttons' corner radius, the light theme's gold in both themes; on
 * a phone a line in the gold of its theme; each at 4.5:1 or better.
 */

import { stopClock } from 'pilot-ui/testing/clock';
import { coloursOf, hue } from 'pilot-ui/testing/colours';
import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { GoldBadges, GoldBar } from '@/components/shell/gold-bar';
import { OUTAGE, THAT_AFTERNOON } from '@/testing/conditions';

test('is the light theme’s gold in both themes off a phone, and its own in each on one, at 4.5:1 or better', async () => {
  stopClock(THAT_AFTERNOON);
  const gold = { conditions: [OUTAGE], onPress: () => Promise.reject(new Error('A button was pressed')) };
  const screen = await render(
    <>
      <GoldBadges {...gold} />
      <GoldBar {...gold} />
      <button type="button" className="btn">
        Save
      </button>
    </>,
  );
  const [badge, line] = [screen.getByTestId('shell.gold-badges.badge'), screen.getByTestId('shell.gold-bar.line')];
  const { borderRadius } = getComputedStyle(screen.getByText('Save').element());
  expect(borderRadius).toBe('8px');
  await expect.element(badge).toHaveStyle({ borderRadius });

  const [badges, lines]: [string[], string[]] = [[], []];
  for (const theme of ['light', 'dark'] as const) {
    await commands.emulateMedia({ colorScheme: theme });
    await expect.element(document.documentElement).toHaveAttribute('data-theme', theme);
    const [own, strip] = [badge, line].map((each) => coloursOf(each.element()));
    expect(own.ratio, `the badge’s contrast in ${theme}`).toBeGreaterThanOrEqual(4.5);
    expect(strip.ratio, `the line’s contrast in ${theme}`).toBeGreaterThanOrEqual(4.5);
    expect(Math.abs(hue(strip.background) - 44), `the line’s hue in ${theme}`).toBeLessThan(5);
    badges.push(own.background.join());
    lines.push(strip.background.join());
  }
  expect(badges[1]).toBe(badges[0]);
  expect(lines[1]).not.toBe(lines[0]);
  expect(lines[0]).toBe(badges[0]);
});
