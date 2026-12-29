/**
 * What the project's menu writes, at the end of its head (F2.4): Join and Leave at once, each with its
 * toast (F127, D011); Finish, Reopen, Archive and Bring back once their dialog is confirmed, no toast
 * after (F5.1, F6, F128), and a refused one toasting the server's reason, its dialog still open; Take
 * the project over switching the unattended flag off and nothing else (F151.1); the list and the head
 * showing the new standing; Finish's open items and Archive's sessions the record's; everything closed
 * on another project (F1.6). What each standing offers is
 * src/components/projects/project-menu.browser.test.tsx's, the dialogs' words, what cancels them and
 * their focus project-menu-dialogs.browser.test.tsx's beside it, a phone's
 * project-menu.touch.test.tsx's. The menu's keys and what closes it, the app's menu's (F177.7), are
 * src/components/shared/menu.browser.test.tsx's, and the focus held in a dialog
 * dialog.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress, type Projects } from '../support/projects';

type Spec = Omit<Parameters<Projects['make']>[0], 'name'>;

const PILOT_LINE = 'Pilot starts nothing more, and auto pilot’s permissions end with the project.';
const ARCHIVE_LINE = 'It leaves the project list for Archived, at the list’s foot.';

test.describe('Join and Leave', () => {
  test('act at once, each with its toast, the project moving between the person’s projects and Other projects', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
  }) => {
    const me = await people.signIn({ name: 'Test Person' });
    const name = makeUnique('Joining');
    const id = await projects.make({ name, members: ['ada'] });
    await projectList.open(id);
    const others = projectList.group('others').root;
    const toast = (text: string) => page.getByTestId('app-shell.toast.item').getByText(text, { exact: true });
    await expect(projectList.tab(name, others)).toBeVisible();

    await projectHead.choose('join');
    await expect(toast(`You joined ${name}.`)).toBeVisible();
    await expect(projectList.tab(name, projectList.mine)).toBeVisible();
    await expect(projectList.tab(name, others)).toHaveCount(0);
    await expect(projectHead.members.locator('.avatar')).toHaveText(['AE', 'TP']);
    expect((await projects.head(id)).members.map((member) => member.handle)).toEqual(['ada', me.handle]);

    await projectHead.choose('leave');
    await expect(toast(`You left ${name}. It moves to Other projects.`)).toBeVisible();
    await expect(projectList.tab(name, others)).toBeVisible();
    await expect(projectList.tab(name, projectList.mine)).toHaveCount(0);
    await expect(projectHead.members.locator('.avatar')).toHaveText(['AE']);
    expect((await projects.head(id)).member).toBe(false);
    await projectHead.menuButton.click();
    await expect(projectHead.menuItems.first()).toHaveText('Join the project');
  });
});

test.describe('Finish', () => {
  test('confirmed, finishes the project with auto pilot off, its open items closed and its archive question put; it moves under Finished, no toast', { tag: ['@core', '@wire'] }, async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
    links,
  }) => {
    const me = await people.signIn();
    const environment = makeUnique('env');
    await links.environment(environment, `${makeUnique('Lab')}-1`);
    const name = makeUnique('Finishing');
    const id = await projects.make({ name, members: [me.handle!], autopilot: true, open_items: 2, environment_id: environment });
    await projectList.open(id);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');

    await projectHead.choose('finish');
    await expect(projectHead.dialog('finish').lines).toHaveText(['2 open items close unanswered.', PILOT_LINE]);
    await projectHead.confirm('finish');
    await expect(projectHead.dialog('finish').root).toHaveCount(0);
    await expect(projectHead.finished).toHaveText('Finished');
    const head = await projects.head(id);
    expect([head.state, head.autopilot, head.open_items]).toEqual(['finished', false, 1]);
    const { items } = await projects.timeline(id);
    expect(items.filter((item) => item.done === null).map((item) => item.kind)).toEqual(['opening', 'archive_question']);

    const finishedAt = (await projects.list()).find((project) => project.id === id)!.finished_at!;
    const day = await page.evaluate((at) => new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' }).format(new Date(at)), finishedAt);
    await expect(projectList.tab(name, projectList.mine)).toHaveCount(0);
    await projectList.row('finished').root.click();
    const finished = projectList.view('finished').root;
    // The tab's badge counts the archive question, its one open item.
    await expect(projectList.tab(name, finished).getByTestId('projects.tab.status')).toHaveText(`Finished ${day}`);
    await expect(projectList.badge(name)).toHaveText('1');
    await expect(page.getByTestId('app-shell.toast.item')).toHaveCount(0);
  });

  test('refused, shows the reason and stays open', { tag: '@wire' }, async ({ page, people, projects, projectHead }) => {
    const me = await people.signIn();
    const name = makeUnique('Raced');
    const id = await projects.make({ name, members: [me.handle!] });
    await projectHead.open(id);
    const dialog = projectHead.dialog('finish');

    await projectHead.choose('finish');
    await projects.transition(id, 'finished');
    await dialog.confirm.click();
    await expect(page.getByTestId('app-shell.toast.item').filter({ hasText: `Cannot finish ${name} because it is finished already` })).toBeVisible();
    await expect(dialog.root).toBeVisible();
    await expect(dialog.confirm).toBeEnabled();
    await dialog.cancel.click();
    await expect(dialog.root).toHaveCount(0);
  });
});

test.describe('Reopen', () => {
  test('confirmed, the project is back in its group with auto pilot off, no toast', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Reopening');
    const id = await projects.make({ name, state: 'finished', members: [me.handle!] });
    await projectList.open(id);
    await projectHead.choose('reopen');
    await projectHead.confirm('reopen');
    await expect(projectHead.dialog('reopen').root).toHaveCount(0);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');
    await expect(projectHead.finished).toHaveCount(0);
    await expect(projectList.tab(name, projectList.mine)).toBeVisible();
    const head = await projects.head(id);
    expect([head.state, head.autopilot]).toEqual(['open', false]);
    await expect(page.getByTestId('app-shell.toast.item')).toHaveCount(0);
  });
});

test.describe('Archive', () => {
  test('names the held session it stops; confirmed, the project leaves the list for Archived, the session stopped, no toast', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Archiving');
    const id = await projects.make({ name, members: [me.handle!], paused: true });
    const held = await projects.startWork(id, { title: 'Renaming the badge', brief: 'Rename it.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(id, held)).state).toBe('held');
    await projectList.open(id);
    await expect(projectList.tab(name, projectList.mine)).toBeVisible();
    const dialog = projectHead.dialog('archive');

    await projectHead.choose('archive');
    await expect(dialog.lines).toHaveText(['The running session stops: Renaming the badge.', ARCHIVE_LINE]);
    await projectHead.confirm('archive');
    await expect(dialog.root).toHaveCount(0);
    await expect(projectHead.archived).toHaveText('Archived');
    await expect(projectList.tab(name)).toHaveCount(0);
    const head = await projects.head(id);
    expect([head.archived, head.state]).toEqual([true, 'open']);
    expect((await projects.work(id, held)).state).toBe('stopped');
    await projectHead.menuButton.click();
    await expect(projectHead.menuItems).toHaveText(['Bring back']);
    await expect(page.getByTestId('app-shell.toast.item')).toHaveCount(0);

    await page.keyboard.press('Escape');
    await projectList.row('archived').root.click();
    await expect(projectList.tab(name, projectList.view('archived').root)).toBeVisible();
  });
});

test.describe('Take the project over', () => {
  test('confirmed, switches the flag off and nothing else: the icon goes, the option with it, the project where it stood, no toast', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
  }) => {
    const me = await people.signIn();
    const cases: Spec[] = [
      { members: [me.handle!, 'ada'], autopilot: true, paused: true },
      { members: [me.handle!], state: 'draft' },
    ];
    for (const spec of cases) {
      const name = makeUnique('Taken over');
      const id = await projects.make({ name, unattended: true, ...spec });
      await projectList.open(id);
      const before = await projects.head(id);
      await expect(projectHead.unattended).toBeVisible();

      await projectHead.choose('take-over');
      await projectHead.confirm('take-over');
      await expect(projectHead.dialog('take-over').root).toHaveCount(0);
      await expect(projectHead.unattended).toHaveCount(0);
      const after = await projects.head(id);
      expect(after).toEqual({ ...before, unattended: false });
      await expect(projectList.tab(name, projectList.mine)).toBeVisible();
      await projectHead.menuButton.click();
      await expect(projectHead.menuItem('take-over')).toHaveCount(0);
      await page.keyboard.press('Escape');
      await expect(page.getByTestId('app-shell.toast.item')).toHaveCount(0);
    }
  });
});

test.describe('Bring back', () => {
  test('confirmed, the project returns to the list where it was, no toast', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
  }) => {
    const me = await people.signIn();
    const [first, middle, last] = [makeUnique('First'), makeUnique('Middle'), makeUnique('Last')];
    const ids: string[] = [];
    for (const name of [first, middle, last]) ids.push(await projects.make({ name, members: [me.handle!] }));
    await projects.transition(ids[1], 'archived');
    await projectList.open(ids[0]);
    const mine = projectList.mine.getByTestId('projects.tab.name');
    await expect(mine).toHaveText([first, last]);

    await projectList.row('archived').root.click();
    await projectList.tab(middle, projectList.view('archived').root).click();
    await expect(projectHead.archived).toBeVisible();

    await projectHead.choose('bring-back');
    await projectHead.confirm('bring-back');
    await expect(projectHead.dialog('bring-back').root).toHaveCount(0);
    await expect(projectHead.archived).toHaveCount(0);
    await expect(projectList.tab(middle, projectList.view('archived').root)).toHaveCount(0);
    expect((await projects.head(ids[1])).archived).toBe(false);
    await expect(page.getByTestId('app-shell.toast.item')).toHaveCount(0);

    await projectList.view('archived').back.click();
    await expect(mine).toHaveText([first, middle, last]);
  });
});

test.describe('Switching projects', () => {
  test('closes the menu and the dialog', { tag: '@flow' }, async ({ page, people, projects, projectHead, projectList }) => {
    const me = await people.signIn();
    const a = await projects.make({ name: makeUnique('A'), members: [me.handle!] });
    const b = makeUnique('B');
    const bId = await projects.make({ name: b, members: [me.handle!] });
    await projectHead.open(a);
    await projectList.tab(b).click();
    await expect(page).toHaveURL(projectAddress(bId));
    await expect(projectHead.name).toHaveText(b);

    // Back and Forward press nothing on the page: only another project closes what is open.
    await projectHead.menuButton.click();
    await expect(projectHead.menu).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(projectAddress(a));
    await expect(projectHead.menuButton).toBeVisible();
    await expect(projectHead.menu).toHaveCount(0);

    await projectHead.choose('finish');
    await expect(projectHead.dialog('finish').root).toBeVisible();
    await page.goForward();
    await expect(page).toHaveURL(projectAddress(bId));
    await expect(projectHead.menuButton).toBeVisible();
    await expect(projectHead.dialog('finish').root).toHaveCount(0);
  });
});
