/**
 * Auto pilot on a phone (F4.5): a press on its row of the project's menu turns it on the record, with
 * the menu open. How the row is drawn, its keys, the dialog it asks in (F4.2) and the menus without it
 * are src/components/projects/autopilot-row.touch.test.tsx's, its warning triangle, alone in the head,
 * switch-warning.spec.ts's, and the head tight-head.spec.ts's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

test.describe('Auto pilot on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('a press on its row of the menu turns it on and off on the record, the menu staying open', { tag: '@core' }, async ({ people, projects, projectHead }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Row'), members: [me.handle!] });
    await projectHead.open(id);
    const row = projectHead.autopilotRow;

    await projectHead.menuButton.tap();
    await expect(row).toHaveAttribute('aria-checked', 'false');
    await row.tap();
    await expect(row).toHaveAttribute('aria-checked', 'true');
    await expect(projectHead.menu).toBeVisible();
    expect((await projects.head(id)).autopilot).toBe(true);

    await row.tap();
    await expect(row).toHaveAttribute('aria-checked', 'false');
    await expect(projectHead.menu).toBeVisible();
    expect((await projects.head(id)).autopilot).toBe(false);
  });
});
