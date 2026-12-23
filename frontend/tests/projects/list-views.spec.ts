/**
 * Finished and Archived at the project list's foot (F1.5, F128.2): each opens a view of its own, off
 * a phone the column's in the list's place under a back arrow, which the browser does not remember,
 * in the narrow width's drawer too; at each view's head the list's find field, "Find a project",
 * which filters that view's projects on the name as one types, the list's own out of its reach, one
 * muted line where none matches, Esc clearing it, the one field Chat's list draws. A finished
 * project on screen opens no view and marks no row. On a phone a view is pushed over the home
 * (phone-home.spec.ts).
 */

import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

const VIEWS = [
  ['finished', 'Finished'],
  ['archived', 'Archived'],
] as const;

/** A project of the view's kind: finished, or archived. */
const ended = (kind: 'finished' | 'archived') => (kind === 'archived' ? { archived: true } : { state: 'finished' as const });

test.describe('Finished and Archived', () => {
  test('Finished opens the column’s own view in the list’s place under a back arrow, its finished projects drawn as tabs; the browser keeps neither view', { tag: '@core' }, async ({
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

    for (const [kind] of VIEWS) {
      await projectList.row(kind).root.click();
      await expect(projectList.view(kind).root).toBeVisible();
      await page.reload();
      await expect(projectList.head).toBeVisible();
      await expect(projectList.view(kind).root).toHaveCount(0);
    }
  });

  for (const [kind, name] of VIEWS) {
    test(`${name}’s find field filters its projects on the name as one types, the list’s out of its reach, one muted line where none matches, Esc clearing it`, async ({
      page,
      people,
      projects,
      projectList,
    }) => {
      const me = await people.signIn();
      const mine = makeUnique('Lighthouse');
      const mineId = await projects.make({ name: mine, members: [me.handle!] });
      const [harbour, beacon] = [makeUnique('Harbour'), makeUnique('Beacon')];
      for (const each of [harbour, beacon]) await projects.make({ name: each, ...ended(kind), members: [me.handle!] });
      await projectList.open(mineId);
      const view = projectList.view(kind);
      const names = view.root.getByTestId('projects.tab.name');
      await projectList.row(kind).root.click();
      await expect(view.find).toHaveAttribute('placeholder', 'Find a project');
      await expect(view.find).toHaveAccessibleName('Find a project');
      await expect(projectList.tab(harbour, view.root)).toBeVisible();
      await expect(view.none).toHaveCount(0);

      // As it is typed, in any case.
      await view.find.pressSequentially(harbour.slice(0, -2).toUpperCase());
      await expect(names).toHaveText([harbour]);
      await view.find.fill('');
      await expect(projectList.tab(beacon, view.root)).toBeVisible();

      // A project of the list is not the view's to find.
      await view.find.fill(mine);
      await expect(names).toHaveCount(0);
      await expect(view.none).toHaveText(`No project matches “${mine}”`);
      const muted = await page.evaluate(() => {
        const probe = document.createElement('span');
        probe.style.color = 'hsl(var(--muted-foreground))';
        document.body.append(probe);
        const colour = getComputedStyle(probe).color;
        probe.remove();
        return colour;
      });
      expect(await view.none.evaluate((line) => getComputedStyle(line).color)).toBe(muted);

      await view.find.press('Escape');
      await expect(view.find).toHaveValue('');
      await expect(view.none).toHaveCount(0);
      await expect(projectList.tab(harbour, view.root)).toBeVisible();
      await expect(projectList.tab(beacon, view.root)).toBeVisible();
      await expect(view.find).toBeFocused();
    });
  }

  test('a view’s find field is Chat’s list’s, laid out as its head lays it out', async ({ people, projects, projectList, shell, chatScreen }) => {
    const me = await people.signIn();
    await projectList.open(await projects.make({ name: makeUnique('Mine'), members: [me.handle!] }));
    await projectList.row('archived').root.click();
    const field = projectList.view('archived').find;

    /** The field's frame and its icon as drawn, and how far in from its pane's left it stands. */
    const drawn = async (input: Locator, pane: Locator) =>
      input.evaluate((element, paneElement) => {
        const frame = element.closest('.find')!;
        const style = getComputedStyle(frame);
        const [box, icon, within] = [frame, frame.querySelector('svg.icon')!, paneElement!].map((each) => each.getBoundingClientRect());
        return {
          height: box.height,
          border: style.borderTopWidth,
          radius: style.borderRadius,
          icon: [icon.left - box.left, icon.width],
          inset: box.left - within.left,
          size: getComputedStyle(element).fontSize,
        };
      }, await pane.elementHandle());

    const ours = await drawn(field, shell.side);
    await chatScreen.open();
    expect(await drawn(chatScreen.list.find, chatScreen.list.root)).toEqual(ours);
  });

  test('a finished project on screen opens no view and marks no row of the list', async ({ page, people, projects, projectList, projectHead }) => {
    const me = await people.signIn();
    const done = makeUnique('Done');
    const doneId = await projects.make({ name: done, state: 'finished', members: [me.handle!] });
    await projectList.open(doneId);
    await expect(projectHead.finished).toBeVisible();

    await expect(projectList.head).toBeVisible();
    await expect(projectList.view('finished').root).toHaveCount(0);
    await expect(projectList.tab(done)).toHaveCount(0);
    await expect(projectList.foot.getByRole('button')).toHaveCount(2);
    await expect(projectList.foot.locator('[aria-current]')).toHaveCount(0);
    const [finished, archived] = await Promise.all(
      (['finished', 'archived'] as const).map((kind) => projectList.row(kind).root.evaluate((row) => getComputedStyle(row).backgroundColor)),
    );
    expect(finished).toBe(archived);
    await expect(page).toHaveURL(projectAddress(doneId));
  });

  test.describe('at the narrow width', () => {
    test.use({ viewport: { width: 1000, height: 800 } });

    test('the rows stand at the drawer’s list’s foot, and each opens its view in the drawer', async ({ people, projects, projectList, shell }) => {
      const me = await people.signIn();
      const mineId = await projects.make({ name: makeUnique('Mine'), members: [me.handle!] });
      const done = makeUnique('Done');
      await projects.make({ name: done, state: 'finished', members: [me.handle!] });
      await projectList.open(mineId);
      await shell.drawerToggle.click();

      await expect(projectList.foot.getByRole('button')).toHaveText([/^Finished\d+$/, 'Archived']);
      await projectList.row('finished').root.click();
      const view = projectList.view('finished');
      await expect(view.root).toBeVisible();
      await view.find.fill(done);
      await expect(view.root.getByTestId('projects.tab.name')).toHaveText([done]);
      await view.back.click();
      await projectList.row('archived').root.click();
      await expect(projectList.tab('Photo album', projectList.view('archived').root)).toBeVisible();
    });
  });

  test.describe('on a phone', () => {
    test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

    test('the rows stand at the home’s foot; a view’s find field filters it, Esc clearing the field and leaving the view open', async ({
      page,
      people,
      projects,
      projectList,
      shell,
    }) => {
      const me = await people.signIn();
      const mine = makeUnique('Mine');
      await projects.make({ name: mine, members: [me.handle!] });
      const [harbour, beacon] = [makeUnique('Harbour'), makeUnique('Beacon')];
      for (const each of [harbour, beacon]) await projects.make({ name: each, archived: true, members: [me.handle!] });
      await shell.open('/');
      // The list read, its rows standing where they stay.
      await expect(projectList.tab(mine)).toBeVisible();
      await expect(shell.homeList.getByTestId('projects.foot').getByRole('button')).toHaveText([/^Finished\d*$/, 'Archived']);

      await projectList.row('archived').root.tap();
      const view = projectList.view('archived');
      await view.find.fill(beacon.toLowerCase());
      await expect(view.root.getByTestId('projects.tab.name')).toHaveText([beacon]);
      await view.find.fill('no such project');
      await expect(view.none).toHaveText('No project matches “no such project”');

      await page.keyboard.press('Escape');
      await expect(view.find).toHaveValue('');
      await expect(view.root).toBeVisible();
      await expect(projectList.tab(harbour, view.root)).toBeVisible();
      await expect(shell.home).toHaveCount(0);
    });
  });
});
