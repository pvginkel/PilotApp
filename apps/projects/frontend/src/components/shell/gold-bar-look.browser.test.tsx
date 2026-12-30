/**
 * The gold bar's look (F125): off a phone a badge in the buttons' corner radius, the light theme's
 * gold in both themes at 4.5:1 or better; on a phone a line in gold tokens of its own, light and
 * dark. The controller unreachable, which nothing dismisses, shows it.
 */

import { describe, expect, test } from 'vitest';
import { commands, userEvent } from 'vitest/browser';
import { GoldBadges, GoldBar } from '@/components/shell/gold-bar';
import { stopClock } from 'pilot-ui/testing/clock';
import { coloursOf, hue } from 'pilot-ui/testing/colours';
import { OUTAGE, THAT_AFTERNOON } from '@/testing/conditions';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

/** The outage's badge and its line on a phone, drawn beside each other, and a button of the app's. */
async function drawn() {
  stopClock(THAT_AFTERNOON);
  const gold = { conditions: [OUTAGE], onOverrule: () => Promise.reject(new Error('An overrule was made')) };
  const screen = await mount(
    <>
      <ShellKeys />
      <GoldBadges {...gold} />
      <GoldBar {...gold} />
      <button type="button" className="btn">
        Save
      </button>
    </>,
  );
  const badges = screen.getByTestId('shell.gold-badges');
  return { badges, badge: badges.getByTestId('shell.gold-badges.badge'), line: screen.getByTestId('shell.gold-bar.line'), button: screen.getByText('Save') };
}

describe('The gold bar', () => {
  test('shows the controller unreachable, a badge in the buttons’ corner radius, its whole line its title, which nothing dismisses', async () => {
    const { badges, badge, button } = await drawn();
    await expect.element(badge).toHaveTextContent('Controller unreachable since 12:00');
    await expect.element(badge).toHaveAttribute('title', 'The controller has been unreachable since 12:00. Nothing starts until it answers.');
    const { borderRadius } = getComputedStyle(button.element());
    expect(borderRadius).toBe('8px');
    await expect.element(badge).toHaveStyle({ borderRadius });

    expect(badges.getByRole('button').query()).toBeNull();
    await badge.click();
    await userEvent.keyboard('{Escape}');
    await expect.element(badge).toBeVisible();
  });

  test('is the light theme’s gold in both themes off a phone, and its own in each on one, at 4.5:1 or better', async () => {
    const { badge, line } = await drawn();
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
});
