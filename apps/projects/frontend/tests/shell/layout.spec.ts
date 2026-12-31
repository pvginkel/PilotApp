/**
 * The frame every screen sits in, as the app draws it for its window (F98.2, F98.3, F111): at the
 * narrow width the side column a drawer, which switching projects or a press on its scrim closes, and
 * on a wide window the column beside the centre again. What the drawer and the bars look like, where
 * they stand and how the drawer moves are src/components/shell/desk-frame.browser.test.tsx's and
 * phone-frame.browser.test.tsx's, and which of the three frames a window has
 * src/hooks/use-narrow.browser.test.tsx's. The browser's own bar takes the bottom tabs' tint on a phone,
 * by the theme-colors the page is served with, and the top bar's off it; that a head and the tabs are
 * that tint is phone-tabs-marks.browser.test.tsx's. That a phone's keyboard shrinks the app rather than panning
 * it is src/index-html.test.ts's.
 */

import type { Page } from '@playwright/test';
import { barColour, servedThemeColours } from '../support/browser-bar';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

const PHONE = { width: 390, height: 844 };
/** The top bar's blue, #568ed2, as the browser computes it. */
const TOP_BAR_COLOUR = 'rgb(86, 142, 210)';

/** A colour as the browser computes it, from the page's tokens: `hsl(var(--side))`. */
function colourOf(page: Page, colour: string): Promise<string> {
  return page.evaluate((css) => {
    const probe = document.createElement('div');
    probe.style.backgroundColor = css;
    document.body.append(probe);
    const computed = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return computed;
  }, colour);
}

test.describe('The frame at the narrow width', () => {
  test.use({ viewport: { width: 1100, height: 800 } });

  test('switching projects from the drawer closes it, and Back finds it closed', { tag: ['@core', '@flow'] }, async ({ page, people, projects, projectList, shell }) => {
    const me = await people.signIn();
    const aId = await projects.make({ name: makeUnique('A'), members: [me.handle!] });
    const b = makeUnique('B');
    const bId = await projects.make({ name: b, members: [me.handle!] });
    await projectList.open(aId);

    await shell.drawerToggle.click();
    await expect(shell.side).toBeVisible();
    await projectList.tab(b).click();
    await expect(page).toHaveURL(projectAddress(bId));
    await expect(shell.side).toBeHidden();
    await expect(shell.scrim).toBeHidden();

    await page.goBack();
    await expect(page).toHaveURL(projectAddress(aId));
    await expect(shell.side).toBeHidden();

    // A press on the scrim beside it closes it too, and a wide window has the side column in its place.
    await shell.drawerToggle.click();
    await expect(shell.side).toBeInViewport();
    await shell.scrim.click({ position: { x: 600, y: 300 } });
    await expect(shell.side).toBeHidden();
    await page.setViewportSize({ width: 1200, height: 800 });
    await expect(shell.drawerToggle).toHaveCount(0);
    await expect(shell.scrim).toHaveCount(0);
    await expect(shell.side).toBeVisible();
  });
});

test.describe('The frame on a phone', () => {
  test.use({ viewport: PHONE });

  test('the page as served names the bar’s colours, before any script runs: the tabs’ tint of each scheme on a phone, the top bar’s off it', { tag: '@platform' }, async ({
    page,
    people,
    shell,
  }) => {
    await people.signIn();
    await shell.open('/profile');
    const served = await servedThemeColours(page);
    expect(served).toHaveLength(3);

    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      expect(await barColour(page, served)).toBe(await colourOf(page, 'hsl(var(--side))'));
    }

    await page.setViewportSize({ width: 1280, height: 720 });
    await expect(shell.topBar).toBeVisible();
    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      expect(await barColour(page, served)).toBe(TOP_BAR_COLOUR);
    }
  });
});
