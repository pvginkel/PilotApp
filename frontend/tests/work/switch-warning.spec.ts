/**
 * The switch's warning triangle (F4.3): beside auto pilot's switch while a work item runs, starts or
 * waits at the gate that its start briefed under the other setting, its hover saying the change
 * applies to work started from now on and a running session keeps its grants; gone once no such
 * work item runs: the switch back, the turn ended, the session stopped. On a phone it stands in the
 * head while the switch is in the menu (F4.5), and a tap on it says what its hover says.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const WARNING = 'The change applies to work started from now on: a running session keeps the grants it was briefed with';
const WORK = { title: 'Surveying the stylesheets', brief: 'Survey the stylesheets.', cwd: '/work/Example' };

test.describe('The switch’s warning triangle', () => {
  test('stands while a running work item was briefed under the other setting, and goes with the switch back and at the turn’s end', async ({
    people,
    projects,
    controller,
    projectHead,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Briefed'), members: [me.handle!] });
    const work = await projects.startWork(project, WORK);
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    const environment = await projects.environment(project, work);
    expect((await projects.work(project, work)).autopilot).toBe(false);
    await projectHead.open(project);
    await expect(projectHead.autopilotWarning).toHaveCount(0);

    await projectHead.autopilot.click();
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    await expect(projectHead.autopilotWarning).toBeVisible();
    await expect(projectHead.autopilotWarning).toHaveAttribute('title', WARNING);
    await expect(projectHead.autopilotWarning).toHaveAttribute('aria-label', WARNING);
    await expect(projectHead.autopilotWarning).toHaveRole('img');

    await projectHead.autopilot.click();
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');
    await expect(projectHead.autopilotWarning).toHaveCount(0);

    await projectHead.autopilot.click();
    await expect(projectHead.autopilotWarning).toBeVisible();
    // The turn ends: the item is done, and nothing briefed otherwise runs.
    await controller.finish(environment.id, 'claude-1');
    await expect(projectHead.autopilotWarning).toHaveCount(0);
  });

  test('a start held at the gate counts, and the triangle goes once it is stopped', async ({ people, projects, projectHead }) => {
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

  test('stands in the head as the menu’s switch turns, a tap on it showing its words inside the window, closed as a popover is, and goes with the switch back and once the work is stopped', async ({
    page,
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Tapped'), members: [me.handle!, 'ada', 'ben'], paused: true });
    const work = await projects.startWork(project, WORK);
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('held');
    await projectHead.open(project);
    const { autopilotRow: row, autopilotWarning: warning, autopilotWarningPopover: words } = projectHead;
    await projectHead.menuButton.tap();
    await expect(row).toHaveAttribute('aria-checked', 'false');
    await expect(warning).toHaveCount(0);

    await row.tap();
    await expect(warning).toBeVisible();
    await expect(projectHead.menu).toBeVisible();
    await row.tap();
    await expect(row).toHaveAttribute('aria-checked', 'false');
    await expect(warning).toHaveCount(0);
    await row.tap();
    await expect(warning).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(projectHead.menu).toHaveCount(0);

    await expect(warning).toHaveAccessibleName(WARNING);
    await expect(warning).toHaveAttribute('title', WARNING);
    await expect(words).toHaveCount(0);
    await warning.tap();
    await expect(words).toHaveText(WARNING);
    const [box, triangle] = [(await words.boundingBox())!, (await warning.boundingBox())!];
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(390);
    expect(box.y).toBeGreaterThanOrEqual(triangle.y + triangle.height);
    // Its words stand whole, under the triangle.
    expect(box.x).toBeLessThan(triangle.x);
    expect(box.x + box.width).toBeGreaterThan(triangle.x);
    expect(await words.locator('.popover-body').evaluate((body) => body.scrollHeight <= body.clientHeight && body.scrollWidth <= body.clientWidth)).toBe(true);
    await warning.tap();
    await expect(words).toHaveCount(0);
    await warning.tap();
    await expect(words).toBeVisible();
    await page.touchscreen.tap(100, 600);
    await expect(words).toHaveCount(0);
    await warning.tap();
    await expect(words).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(words).toHaveCount(0);
    await expect(warning).toBeVisible();

    await projects.stop(work);
    await expect(warning).toHaveCount(0);
  });
});
