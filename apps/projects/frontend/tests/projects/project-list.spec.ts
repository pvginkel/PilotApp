/**
 * The project list (F1) as the server fills it: the person's projects, then Other projects, with its
 * count, open while it holds the project on screen, then Finished with its count at the list's foot; a
 * tile's plan as its donut; the group's chevron, remembered; each project at its own address, the bare
 * address opening the one the browser remembers; the archived projects (D012); the list read again as
 * the window comes back into focus; and "No projects yet" where there is none. How the list, its head
 * and its find field are drawn and behave is src/components/projects/project-list.browser.test.tsx's, a
 * tile's look project-tile.browser.test.tsx's, where the parts stand beside Chat's list's
 * list-grid.browser.test.tsx's, a tile's words src/lib/utils/status-labels.test.ts's, and which project
 * the bare address opens once the remembered one left the list src/hooks/project-to-open.test.ts's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

const step = (id: string, status: 'pending' | 'in_progress' | 'done') => ({ id, title: `Step ${id}`, status });

test.describe('The project list', () => {
  test('lists the person’s projects first, then Other projects with its count, open while it holds the project on screen, then Finished with its count, a tile’s plan its donut', { tag: ['@core', '@wire'] }, async ({
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const mine = makeUnique('Mine');
    await projects.make({ name: mine, tasks: [step('a', 'done'), step('b', 'in_progress'), step('c', 'pending')], members: [me.handle!] });
    const draft = makeUnique('Draft');
    await projects.make({ name: draft, state: 'draft', members: [me.handle!] });
    const other = makeUnique('Other');
    const otherId = await projects.make({ name: other, members: ['ada'] });
    const done = makeUnique('Done');
    await projects.make({ name: done, state: 'finished', members: [me.handle!] });
    const listed = await projects.list();
    await projectList.open(otherId);

    await expect(projectList.mine.getByTestId('projects.tab.name')).toHaveText([mine, draft]);
    // The donut's parts, the step done, the one in progress and the rest.
    await expect(projectList.tab(mine).getByTestId('projects.tab.ring').locator('circle')).toHaveCount(3);
    const others = projectList.group('others');
    await expect(others.toggle).toHaveText(`Other projects${listed.filter((p) => !p.member && p.state !== 'finished').length}`);
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'true');
    for (const name of [other, 'Recipe box']) await expect(projectList.tab(name, others.root)).toBeVisible();
    await expect(projectList.row('finished').count).toHaveText(String(listed.filter((p) => p.state === 'finished').length));
    // Neither the finished projects nor the archived one are in the list.
    for (const name of [done, 'Bike repair log', 'Photo album']) await expect(projectList.tab(name)).toHaveCount(0);

    // The group falls back once the project on screen is not in it.
    await projectList.tab(mine).click();
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'false');
  });
});

test.describe('The groups’ chevrons', () => {
  test('are remembered in the browser', { tag: '@persist' }, async ({ page, people, projects, projectList }) => {
    const me = await people.signIn();
    const mine = await projects.make({ name: makeUnique('Mine'), members: [me.handle!] });
    await projectList.open(mine);
    const others = projectList.group('others');

    await others.toggle.click();
    await page.reload();
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'true');
    // Finished is no group, and the browser keeps no chevron of it.
    expect(await page.evaluate(() => JSON.parse(localStorage.getItem('pilot')!).chevrons)).toEqual({ others: true });

    await others.toggle.click();
    await page.reload();
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'false');
  });
});

test.describe('A project’s address', () => {
  test('the bare address opens the project the browser remembers', { tag: '@flow' }, async ({ page, people, projects, projectList, projectHead, shell }) => {
    const me = await people.signIn();
    const firstId = await projects.make({ name: makeUnique('First'), members: [me.handle!] });
    const second = makeUnique('Second');
    const secondId = await projects.make({ name: second, members: [me.handle!] });

    // Nothing remembered yet: the list's first.
    await shell.open('/');
    await expect(page).toHaveURL(projectAddress(firstId));

    await projectList.tab(second).click();
    await expect(page).toHaveURL(projectAddress(secondId));
    await expect(projectHead.name).toHaveText(second);
    await shell.open('/');
    await expect(page).toHaveURL(projectAddress(secondId));
    await expect(projectList.tab(second)).toHaveAttribute('aria-current', 'page');
  });
});

test.describe('The archived projects', () => {
  test('open from the row at the list’s foot, drawn as tabs, with a back arrow to the list', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const mine = makeUnique('Mine');
    const mineId = await projects.make({ name: mine, members: [me.handle!] });
    const archived = makeUnique('Archived');
    const archivedId = await projects.make({ name: archived, archived: true, tasks: [step('a', 'in_progress')], members: [me.handle!] });
    await projectList.open(mineId);
    await expect(projectList.tab(archived)).toHaveCount(0);

    const view = projectList.view('archived');
    await projectList.row('archived').root.click();

    await expect(view.root).toContainText('Archived');
    await expect(projectList.tab(mine)).toHaveCount(0);
    await expect(projectList.tab('Photo album', view.root)).toBeVisible();
    await expect(projectList.tab(archived, view.root).getByTestId('projects.tab.status')).toHaveText('Step a');

    await projectList.tab(archived).click();
    await expect(page).toHaveURL(projectAddress(archivedId));
    await expect(projectList.tab(archived)).toHaveAttribute('aria-current', 'page');

    await view.back.click();
    await expect(view.root).toBeHidden();
    await expect(projectList.find).toBeVisible();
    await expect(projectList.tab(mine, projectList.mine)).toBeVisible();
  });
});

test.describe('Refetching', () => {
  test('the list reads the record again when the window comes back into focus, the stream down', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    projectList,
    shell,
    outage,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const mine = await projects.make({ name: makeUnique('Mine'), members: [me.handle!] });
    await projectList.open(mine);
    await deploymentSse.ensureConnected();

    // A new project raises `project_changed`, which an open stream would bring in. The stream goes
    // down and stays down, each attempt to open it again failing: the page lies under its tint
    // (F149), and the list under it.
    await outage.drop();
    await expect(shell.connection).toBeVisible();
    expect((await deploymentSse.getStatus()).isConnected).toBe(false);

    const later = makeUnique('Later');
    await projects.make({ name: later, members: [me.handle!] });
    await expect(projectList.tab(later)).toHaveCount(0);

    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange', { bubbles: true })));
    await expect(projectList.tab(later, projectList.mine)).toBeVisible();
  });
});

test.describe('With no project', () => {
  test('the centre reads “No projects yet”', { tag: '@flow' }, async ({ page, people, projects, projectList, shell }) => {
    await people.signIn();
    // The worker's database is never reset: every project it lists archived at once, brought back after.
    const archived = await projects.archiveListed();
    try {
      await shell.open('/');
      await expect(projectList.empty).toHaveText('No projects yet');
      await expect(shell.centre.getByTestId('projects.empty')).toBeVisible();
      await expect(projectList.tabs).toHaveCount(0);
      await expect(page).toHaveURL('/projects');
    } finally {
      await projects.bringBack(archived);
    }
  });
});
