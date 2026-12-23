/**
 * Auto pilot on a phone (F4.5): its switch the first row of the project's menu, auto pilot's mark,
 * its name and the switch at the row's end, a press turning it with the menu open; where it asks
 * first (F4.2) the press opens the same dialog as the head's switch, the menu closing under it; a
 * draft's, a finished and an archived project's menu without the row. Its warning triangle, alone
 * in the head, is switch-warning.spec.ts's, and the head tight-head.spec.ts's.
 */

import { expectAutopilotIcon } from '../support/autopilot-icon';
import { cssColour } from '../support/contrast';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { Projects } from '../support/projects';
import { PHONE_ZOOM } from '../support/screen';

type Spec = Omit<Parameters<Projects['make']>[0], 'name'>;

const CONFIRMING = '```decision id=C1\ntype: confirmation\nproposal: Push the release to production\nbecause: auto-pilot-off\n```\n';

test.describe('Auto pilot on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('is the menu’s first row, its mark, its name and the switch at the row’s end; a press turns it on and off, the menu staying open', { tag: '@core' }, async ({
    page,
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Row'), members: [me.handle!] });
    await projectHead.open(id);
    const row = projectHead.autopilotRow;
    const track = row.locator('.track');

    await projectHead.menuButton.tap();
    await expect(projectHead.autopilot).toHaveCount(0);
    await expect(projectHead.menuItems).toHaveText(['Auto pilot', 'Leave the project', 'Finish the project…', 'Archive the project']);
    await expect(projectHead.menuItems.first()).toHaveAttribute('data-testid', 'project.menu.autopilot');
    await expect(row).toHaveRole('menuitemcheckbox');
    await expect(row).toHaveAccessibleName('Auto pilot');
    await expect(row).toHaveAttribute('title', 'Auto pilot hands the project to Pilot; it still asks on the held column');
    await expect(row).toHaveAttribute('aria-checked', 'false');
    await expectAutopilotIcon(row);
    // The mark stands where the other rows' icons do, and the switch ends the row, level with its words.
    const icons = projectHead.menuItems.locator('svg');
    const [own, mark, next, end] = (await Promise.all([row, icons.first(), icons.nth(1), track].map((part) => part.boundingBox()))).map((box) => box!);
    expect(mark.x).toBeCloseTo(next.x, 1);
    expect(mark.width).toBeCloseTo(next.width, 1);
    expect(own.x + own.width - (end.x + end.width)).toBeCloseTo(10 * PHONE_ZOOM, 1);
    expect(end.width).toBeCloseTo(32 * PHONE_ZOOM, 1);
    expect(end.y + end.height / 2).toBeCloseTo(own.y + own.height / 2, -1);

    await row.tap();
    await expect(row).toHaveAttribute('aria-checked', 'true');
    await expect(track).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--primary))'));
    await expect(projectHead.menu).toBeVisible();
    expect((await projects.head(id)).autopilot).toBe(true);

    await row.tap();
    await expect(row).toHaveAttribute('aria-checked', 'false');
    await expect(projectHead.menu).toBeVisible();
    expect((await projects.head(id)).autopilot).toBe(false);

    await page.touchscreen.tap(100, 600);
    await expect(projectHead.menu).toHaveCount(0);
  });

  test('takes the focus as the menu opens and turns on Enter, the focus and the menu staying', async ({ page, people, projects, projectHead }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Keys'), members: [me.handle!] });
    await projectHead.open(id);
    const row = projectHead.autopilotRow;

    await projectHead.menuButton.focus();
    await page.keyboard.press('Enter');
    await expect(row).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(row).toHaveAttribute('aria-checked', 'true');
    await expect(row).toBeFocused();
    await page.keyboard.press('ArrowDown');
    await expect(projectHead.menuItem('leave')).toBeFocused();
    await page.keyboard.press('ArrowUp');
    await expect(row).toBeFocused();
  });

  test('asks first where confirmations it would take are open: the dialog, the menu closing under it, its Yes and its No each turning it on', async ({
    people,
    projects,
    projectHead,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Asks'), members: [me.handle!] });
    const confirmation = await projects.place(id, { kind: 'confirmation', title: 'Ship 1.2?', text: CONFIRMING });
    await timeline.open(id);
    const { autopilotRow: row, autopilotDialog: dialog } = projectHead;

    await projectHead.menuButton.tap();
    await row.tap();
    await expect(dialog.root).toBeVisible();
    await expect(dialog.title).toHaveText('Answer what auto pilot would take?');
    await expect(dialog.no).toBeFocused();
    await expect(projectHead.menu).toHaveCount(0);
    expect((await projects.head(id)).autopilot).toBe(false);

    await dialog.no.tap();
    await expect(dialog.root).toHaveCount(0);
    await expect(projectHead.menuButton).toBeFocused();
    await expect(projectHead.menu).toHaveCount(0);
    expect(await projects.head(id)).toMatchObject({ autopilot: true, autopilot_may_take: 1 });
    expect((await projects.block(id, confirmation)).answer).toBeNull();

    // Turning it off asks nothing, so the menu stays; on again, it asks again.
    await projectHead.menuButton.tap();
    await expect(row).toHaveAttribute('aria-checked', 'true');
    await row.tap();
    await expect(row).toHaveAttribute('aria-checked', 'false');
    await expect(projectHead.menu).toBeVisible();
    await expect(dialog.root).toHaveCount(0);
    await row.tap();
    await expect(dialog.root).toBeVisible();
    await expect(projectHead.menu).toHaveCount(0);

    await dialog.yes.tap();
    await expect(dialog.root).toHaveCount(0);
    await expect(timeline.item(confirmation).root).toHaveAttribute('data-state', 'done');
    expect(await projects.block(id, confirmation)).toMatchObject({ answer: 'Yes', via: 'autopilot', by: { handle: me.handle } });
    expect(await projects.head(id)).toMatchObject({ autopilot: true, autopilot_may_take: 0 });
    await projectHead.menuButton.tap();
    await expect(row).toHaveAttribute('aria-checked', 'true');
  });

  test('is on no draft’s, no finished and no archived project’s menu', async ({ people, projects, projectHead }) => {
    const me = await people.signIn();
    const cases: [Spec, string[]][] = [
      [{ members: [me.handle!], state: 'draft' }, ['Leave the project', 'Archive the project']],
      [{ members: [me.handle!], state: 'finished' }, ['Leave the project', 'Reopen the project', 'Archive the project']],
      [{ members: [me.handle!], archived: true }, ['Bring back']],
      [{ members: [me.handle!], state: 'finished', archived: true }, ['Bring back']],
    ];
    for (const [spec, items] of cases) {
      await projectHead.open(await projects.make({ name: makeUnique('Rowless'), ...spec }));
      await projectHead.menuButton.tap();
      await expect(projectHead.menuItems).toHaveText(items);
    }
  });
});
