/**
 * Not on a phone (F160.9): no screens' tabs and no dashboard, its module never read; a dashboard
 * address shows the app, its hash taken off in place, on Back into such an entry too. That a phone on
 * its side is one, and that a window narrowed to a phone's width keeps a dashboard drawn, out of
 * sight, are src/hooks/use-narrow.browser.test.tsx's and use-screens.browser.test.tsx's. A
 * dashboard link in a reply of Pilot's, its words alone there, is src/components/shared/markdown.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

const PHONE = { width: 390, height: 844 };
/** A dashboard address of a tab and its view's state, as a link names one. */
const VIEW = '#dash/t1/t=qw&by=project&m=cost.sum&col=none';

test.describe('On a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('a dashboard address shows the app at its path, its hash taken off in place, with no screens’ tabs and no dashboard, its module never read', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    shell,
    phoneTabs,
    dashboard,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Phone'), members: [me.handle!] });
    const moduleReads = dashboard.moduleReads();

    await shell.open(`${projectAddress(project)}${VIEW}`);
    await expect(page).toHaveURL(projectAddress(project));
    await expect(phoneTabs.root).toBeVisible();
    await expect(shell.screens).toHaveCount(0);
    await expect(dashboard.screen).toHaveCount(0);

    // Under the project only the home's entry, which it lies over.
    await page.goBack();
    await expect(page).toHaveURL('/');
    await expect(shell.home).toBeVisible();

    // Within the page, as a link goes there.
    await page.goto(`/${VIEW}`);
    await expect(page).toHaveURL('/');
    await expect(shell.home).toBeVisible();
    await expect(dashboard.screen).toHaveCount(0);
    expect(moduleReads()).toBe(0);
  });
});

test.describe('A window narrowed to a phone’s width', () => {
  test('shows the app on Back into a dashboard’s entry, its hash taken off there too', { tag: '@flow' }, async ({ page, people, projects, shell, timeline, phoneTabs, dashboard }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Narrowed'), members: [me.handle!] });
    await timeline.open(project);
    await shell.dashboardTab.click();
    await expect(dashboard.screen).toBeVisible();
    await shell.projectsTab.click();
    await expect(shell.app).toBeVisible();
    // Narrowed on the project, the phone's home is put in its entry's place, the project over it.
    await page.setViewportSize(PHONE);
    await expect(phoneTabs.root).toBeVisible();
    await page.goBack();
    await expect(shell.home).toBeVisible();
    const addresses: string[] = [];
    page.on('framenavigated', (frame) => {
      if (frame === page.mainFrame()) addresses.push(new URL(frame.url()).pathname + new URL(frame.url()).hash);
    });

    await page.goBack();
    await expect(page).toHaveURL(projectAddress(project));
    await expect(phoneTabs.root).toBeVisible();
    expect(addresses[0]).toBe(`${projectAddress(project)}#dash`);
    await expect(dashboard.screen).toBeHidden();
  });
});
