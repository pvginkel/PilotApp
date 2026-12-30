/**
 * The screens' tabs in the top bar (screen-nav.tsx; F160.1, F175.1, D347), as they are drawn: their
 * place, their icons and names, where each goes, and the line under the one showing and under a
 * hovered one. What a press shows, and the browser's history with it, is
 * tests/dashboard/screens.spec.ts's.
 */

import { expect, test } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { WholeTopBar } from '@/testing/heads';
import { mount } from '@/testing/mount';

const AT = '/projects/camping';

/** The line under a tab's icon, as the browser computes it. */
function marker(tab: Locator) {
  const { width, height, bottom, borderRadius, backgroundColor: background } = getComputedStyle(tab.element(), '::after');
  return { width, height, bottom, borderRadius, background };
}

test('stand in the top bar after the name, Projects, Chat and Dashboard, each an icon alone, its name its tooltip and accessible name; a white line under the one showing, the faint line under a hovered one', async () => {
  const screen = await mount(<WholeTopBar />, { at: AT });
  const nav = screen.getByTestId('shell.screens');
  const [projects, chat, dashboard] = ['projects', 'chat', 'dashboard'].map((name) => screen.getByTestId(`shell.screens.${name}`));
  const tabs = [
    { tab: projects, name: 'Projects', icon: 'svg:not(.lucide)', href: AT },
    { tab: chat, name: 'Chat', icon: 'svg.lucide-message-square-text', href: `${AT}#chat/` },
    { tab: dashboard, name: 'Dashboard', icon: 'svg.lucide-chart-column', href: `${AT}#dash` },
  ];
  await expect.element(nav).toBeVisible();
  expect(nav.css('a').elements()).toEqual(tabs.map(({ tab }) => tab.element()));
  expect(screen.css('.brand').element().nextElementSibling).toBe(nav.element());
  const bar = boxOf(screen.getByTestId('app-shell.topbar'));
  for (const { tab, name, icon, href } of tabs) {
    expect(tab.element().textContent).toBe('');
    await expect.element(tab).toHaveAccessibleName(name);
    await expect.element(tab).toHaveAttribute('title', name);
    expect(tab.css('svg').elements()).toHaveLength(1);
    expect(tab.css(icon).elements()).toHaveLength(1);
    expect(getComputedStyle(tab.css('svg').element()).width).toBe('22px');
    expect(getComputedStyle(tab.element()).color).toBe('rgb(255, 255, 255)');
    const place = boxOf(tab);
    expect([place.width, place.y, place.height]).toEqual([40, bar.y, bar.height]);
    // The line: 28 by 3 px with square ends, 10 px off the bar's bottom, centred under the icon.
    expect(marker(tab)).toMatchObject({ width: '28px', height: '3px', bottom: '10px', borderRadius: '0px' });
    await expect.element(tab).toHaveAttribute('href', href);
  }
  // The operator's project glyph, not the app's project icon.
  expect(projects.css('svg path').elements()[0].getAttribute('d')).toBe('M3 7V5a2 2 0 0 1 2-2h2');
  // Side by side, the open one's name its tooltip too.
  expect(boxOf(chat).x).toBe(boxOf(projects).x + 40);
  await expect.element(projects).toHaveAttribute('aria-current', 'page');
  await expect.element(chat).not.toHaveAttribute('aria-current');
  await expect.element(dashboard).not.toHaveAttribute('aria-current');
  expect(marker(projects).background).toBe('rgb(255, 255, 255)');
  expect(marker(dashboard).background).toBe('rgba(0, 0, 0, 0)');

  await dashboard.hover();
  await expect.poll(() => marker(dashboard).background).toBe('rgba(255, 255, 255, 0.4)');
  await userEvent.unhover(dashboard);

  await dashboard.click();
  await expect.element(dashboard).toHaveAttribute('aria-current', 'page');
  await expect.element(projects).not.toHaveAttribute('aria-current');
  await expect.element(dashboard).toHaveAccessibleName('Dashboard');
  await userEvent.unhover(dashboard);
  await expect.poll(() => marker(dashboard).background).toBe('rgb(255, 255, 255)');
  expect(marker(projects).background).toBe('rgba(0, 0, 0, 0)');
});
