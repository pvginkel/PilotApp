/**
 * Finished and Archived at the project list's foot (F1.5, F128.2): each opens a view of its own, off a
 * phone the column's in the list's place under a back arrow, which the browser does not remember, a
 * finished project on screen opening none. A view's find field is
 * src/components/projects/list-views.browser.test.tsx's, and where it stands list-grid.browser.test.tsx's.
 * On a phone a view is pushed over the home (phone-home.spec.ts).
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

test.describe('Finished and Archived', () => {
  test('Finished opens the column’s own view in the list’s place under a back arrow, its finished projects drawn as tabs; the browser keeps neither view', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const mine = makeUnique('Mine');
    const mineId = await projects.make({ name: mine, members: [me.handle!] });
    const done = makeUnique('Done');
    const doneId = await projects.make({ name: done, state: 'finished', members: [me.handle!] });
    const other = makeUnique('Other done');
    await projects.make({ name: other, state: 'finished', members: ['ada'] });
    await projectList.open(mineId);
    const view = projectList.view('finished');

    await projectList.row('finished').root.click();
    await expect(view.root).toBeVisible();
    await expect(projectList.head).toHaveCount(0);
    await expect(projectList.foot).toHaveCount(0);
    await expect(view.root.locator('.tabs-head')).toHaveText('Finished');
    // Member or not, every finished project, the seed's among them.
    for (const name of [done, other, 'Bike repair log']) await expect(projectList.tab(name, view.root)).toBeVisible();
    await expect(projectList.tab(mine)).toHaveCount(0);

    await projectList.tab(done).click();
    await expect(page).toHaveURL(projectAddress(doneId));
    await expect(projectList.tab(done, view.root)).toHaveAttribute('aria-current', 'page');

    await view.back.click();
    await expect(view.root).toHaveCount(0);
    await expect(projectList.tab(mine, projectList.mine)).toBeVisible();

    for (const kind of ['finished', 'archived'] as const) {
      await projectList.row(kind).root.click();
      await expect(projectList.view(kind).root).toBeVisible();
      await page.reload();
      await expect(projectList.head).toBeVisible();
      await expect(projectList.view(kind).root).toHaveCount(0);
    }
  });
});
