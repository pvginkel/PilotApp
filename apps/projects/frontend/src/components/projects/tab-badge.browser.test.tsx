/**
 * The badge on a project's tab (F1.4), from the count of the items waiting on the person: none with
 * nothing waiting, blue with one, orange while one is urgent, and a blue ring while the only item it
 * counts is folded on the timeline (F12.3), urgent or not, each readable in light and dark on the
 * list. What the count takes in is the backend's to say, and that a fold rings the badge live
 * tests/projects/badge.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { commands, type Locator } from 'vitest/browser';
import type { ProjectTab } from '@/hooks/use-projects';
import { coloursOf, cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';
import { Column, projectTab, Tile } from '@/testing/project-list';

/** The side column with a tab for each project, by its name, `badges` its badge. */
async function listed(badges: Record<string, ProjectTab['badge']>, over: Partial<ProjectTab> = {}) {
  const screen = await mount(
    <Column width={300}>
      {Object.entries(badges).map(([name, badge]) => (
        <Tile key={name} project={projectTab({ ...over, id: name, address: name, name, badge })} />
      ))}
    </Column>,
  );
  const tab = (name: string) => screen.getByTestId('projects.tab').filter({ hasText: name });
  return { column: screen.getByRole('navigation'), tab, badge: (name: string) => tab(name).getByTestId('projects.tab.badge') };
}

/** A text's colours over the first opaque background under it: the column's, where neither the badge nor its tab has one. */
function coloursOver(text: Locator, column: Locator) {
  const probe = document.createElement('span');
  probe.style.color = getComputedStyle(text.element()).color;
  let under: Element = text.element();
  while (under !== column.element() && getComputedStyle(under).backgroundColor === 'rgba(0, 0, 0, 0)') under = under.parentElement!;
  probe.style.backgroundColor = getComputedStyle(under).backgroundColor;
  document.body.append(probe);
  const colours = coloursOf(probe);
  probe.remove();
  return colours;
}

const THEMES = ['light', 'dark'] as const;

describe('A tab’s badge', () => {
  test('stands on no tab with nothing waiting', async () => {
    // With a plan, whose donut stands in the badge's place, and with none.
    for (const total of [0, 2]) {
      const name = `Calm ${total}`;
      const { tab, badge } = await listed({ [name]: { count: 0, urgent: false, folded: 0 } }, { progress: { done: 0, total, in_progress: [] } });
      await expect.element(tab(name)).toBeVisible();
      expect(badge(name).query()).toBeNull();
    }
  });

  test('is orange when one of the items is urgent, blue when none is, readable in light and dark', async () => {
    const { badge } = await listed({ Calm: { count: 1, urgent: false, folded: 0 }, Urgent: { count: 2, urgent: true, folded: 0 } });
    await expect.element(badge('Urgent')).toHaveTextContent('2');
    await expect.element(badge('Urgent')).toHaveAttribute('data-urgent', 'true');
    await expect.element(badge('Calm')).toHaveAttribute('data-urgent', 'false');
    for (const theme of THEMES) {
      await commands.emulateMedia({ colorScheme: theme });
      expect(document.documentElement.dataset.theme).toBe(theme);
      const [orange, blue] = ['Urgent', 'Calm'].map((name) => coloursOf(badge(name).element()));
      const [red, green, b] = orange!.background;
      expect(red > green && green > b, `orange in ${theme}: ${orange!.background}`).toBe(true);
      expect(blue!.background[2], `blue in ${theme}: ${blue!.background}`).toBeGreaterThan(blue!.background[0]);
      expect(orange!.ratio, `the urgent badge's contrast in ${theme}`).toBeGreaterThanOrEqual(4.5);
      expect(blue!.ratio, `the badge's contrast in ${theme}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  test('is a blue ring around its number while the only item it counts is folded, urgent or not, readable on the list in light and dark', async () => {
    const { column, badge } = await listed({ Calm: { count: 1, urgent: false, folded: 1 }, Urgent: { count: 1, urgent: true, folded: 1 } });
    for (const theme of THEMES) {
      await commands.emulateMedia({ colorScheme: theme });
      expect(document.documentElement.dataset.theme).toBe(theme);
      for (const name of ['Calm', 'Urgent']) {
        await expect.element(badge(name)).toHaveAttribute('data-ring', 'true');
        await expect.element(badge(name)).toHaveTextContent('1');
        const { backgroundColor, boxShadow, color } = getComputedStyle(badge(name).element());
        expect(backgroundColor).toBe('rgba(0, 0, 0, 0)');
        expect(boxShadow).toBe(`${color} 0px 0px 0px 1.5px inset`);
        const { text, ratio } = coloursOver(badge(name), column);
        expect(text[2], `the ring's blue in ${theme}: ${text}`).toBeGreaterThan(text[0]);
        if (theme === 'light') expect(color).toBe(cssColour('hsl(var(--primary-strong))'));
        expect(ratio, `the ring's contrast in ${theme}`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });
});
