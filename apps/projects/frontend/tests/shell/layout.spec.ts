/**
 * The frame every screen sits in, as the app draws it for its window (F98.2, F98.3): at the
 * narrow width the side column a drawer, which the button at the start of a project's head slides in, and
 * switching projects or a press on its scrim closes, and on a wide window the column beside the centre
 * again. A screen with no head has the button alone. What the drawer and its button look like, where they
 * stand and how the drawer moves are src/components/shell/desk-frame.browser.test.tsx's, and which of the
 * three frames a window has src/hooks/use-narrow.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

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

  test('a screen with no head has the button for the list alone, which slides it in over the screen', { tag: '@flow' }, async ({ page, people, projects, projectList, shell }) => {
    const me = await people.signIn();
    const name = makeUnique('Listed');
    const id = await projects.make({ name, members: [me.handle!] });
    // An address of no project, whose screen stays empty.
    await expectConsoleError(page, /404/);
    await shell.open(`/projects/${makeUnique('gone').toLowerCase()}`);
    await expect(shell.centre.locator('header')).toHaveCount(0);

    await shell.drawerToggle.click();
    await expect(shell.side).toBeInViewport();
    await projectList.tab(name).click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(shell.side).toBeHidden();
    await expect(shell.drawerToggle).toBeVisible();
  });
});
