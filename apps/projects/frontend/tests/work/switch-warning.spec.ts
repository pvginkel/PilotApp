/**
 * The switch's warning triangle (F4.3): beside auto pilot's switch while a work item runs, starts or
 * waits at the gate that its start briefed under the other setting; gone once no such work item runs.
 * On a phone it stands in the head while the switch is in the menu (F4.5), which stays open as it comes.
 * What it says, when it stands and how it goes with the switch back and at the turn's end are
 * src/components/projects/autopilot-warning.browser.test.tsx's, and the words a tap on it shows on a
 * phone autopilot-warning.touch.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const WORK = { title: 'Surveying the stylesheets', brief: 'Survey the stylesheets.', cwd: '/work/Example' };

test.describe('The switch’s warning triangle', () => {
  test('a start held at the gate counts, and the triangle goes once it is stopped', { tag: '@live' }, async ({ people, projects, projectHead }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Held'), members: [me.handle!], autopilot: true, paused: true });
    const work = await projects.startWork(project, WORK);
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('held');
    await projectHead.open(project);
    await expect(projectHead.autopilotWarning).toHaveCount(0);

    await projectHead.autopilot.click();
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');
    await expect(projectHead.autopilotWarning).toBeVisible();

    await projects.stop(work);
    await expect(projectHead.autopilotWarning).toHaveCount(0);
  });
});

test.describe('The triangle on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('stands in the head as the menu’s switch turns, the menu staying open, and goes once the work is stopped', { tag: '@live' }, async ({ people, projects, projectHead }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Tapped'), members: [me.handle!], paused: true });
    const work = await projects.startWork(project, WORK);
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('held');
    await projectHead.open(project);
    const { autopilotRow: row, autopilotWarning: warning } = projectHead;
    await projectHead.menuButton.tap();
    await expect(row).toHaveAttribute('aria-checked', 'false');
    await expect(warning).toHaveCount(0);

    await row.tap();
    await expect(warning).toBeVisible();
    await expect(projectHead.menu).toBeVisible();

    await projects.stop(work);
    await expect(warning).toHaveCount(0);
  });
});
