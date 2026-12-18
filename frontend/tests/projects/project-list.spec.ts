/**
 * The project list (F1): the person's projects, then Other projects and Finished, each group with
 * its count and a remembered chevron; a tab's name, its status icon before it, its ticket id on one
 * line and its status line, every step in progress in it, at most two lines; the tabs, the groups'
 * chevrons and a draft's text on Chat's list's grid, beside a chat row's columns (F175.7); each
 * project at its own address, the bare address opening the one the browser remembers; the archived
 * projects (D012).
 */

import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

const step = (id: string, status: 'pending' | 'in_progress' | 'done') => ({ id, title: `Step ${id}`, status });

test.describe('The project list', () => {
  test('lists the person’s projects first, then Other projects and Finished, each with its count', async ({
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const mine = await projects.make({ name: makeUnique('Mine'), members: [me.handle!] });
    const draft = makeUnique('Draft');
    await projects.make({ name: draft, state: 'draft', members: [me.handle!] });
    const other = makeUnique('Other');
    await projects.make({ name: other, members: ['ada'] });
    const done = makeUnique('Done');
    await projects.make({ name: done, state: 'finished', members: [me.handle!] });
    const listed = await projects.list();
    await projectList.open(mine);

    await expect(projectList.head).toHaveText('Projects');
    await expect(projectList.mine.getByTestId('projects.tab.name')).toHaveText([listed.find((p) => p.id === mine)!.name!, draft]);
    const others = projectList.group('others');
    const finished = projectList.group('finished');
    await expect(others.toggle).toHaveText(`Other projects${listed.filter((p) => !p.member && p.state !== 'finished').length}`);
    await expect(finished.toggle).toHaveText(`Finished${listed.filter((p) => p.state === 'finished').length}`);
    // Closed while the project on screen is in neither.
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(others.root.getByTestId('projects.tab')).toHaveCount(0);
    await expect(finished.toggle).toHaveAttribute('aria-expanded', 'false');

    await others.toggle.click();
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'true');
    await expect(projectList.tab(other, others.root)).toBeVisible();
    await expect(projectList.tab('Recipe box', others.root)).toBeVisible();
    await finished.toggle.click();
    await expect(projectList.tab(done, finished.root)).toBeVisible();
    await expect(projectList.tab('Bike repair log', finished.root)).toBeVisible();
    // The archived project is not in the list.
    await expect(projectList.tab('Photo album')).toHaveCount(0);
  });

  test('a tab shows the name, the ticket id and the status line', async ({ people, projects, projectList }) => {
    const me = await people.signIn();
    const member = { members: [me.handle!] };
    const notStarted = makeUnique('Not started');
    const first = await projects.make({ name: notStarted, ticket: 'PL-7', tasks: [step('a', 'pending')], ...member });
    const named = makeUnique('Draft');
    await projects.make({ name: named, state: 'draft', ...member });
    await projects.make({ state: 'draft', ...member });
    const between = makeUnique('Between');
    await projects.make({ name: between, tasks: [step('a', 'done'), step('b', 'pending'), step('c', 'pending')], ...member });
    const one = makeUnique('One');
    await projects.make({ name: one, tasks: [step('a', 'done'), step('b', 'in_progress'), step('c', 'pending')], ...member });
    const two = makeUnique('Two');
    await projects.make({ name: two, tasks: [step('a', 'in_progress'), step('b', 'pending'), step('c', 'in_progress')], ...member });
    const all = makeUnique('All');
    await projects.make({ name: all, tasks: [step('a', 'done'), step('b', 'done')], ...member });
    await projectList.open(first);

    const status = (name: string) => projectList.tab(name).getByTestId('projects.tab.status');
    await expect(projectList.tab(notStarted).getByTestId('projects.tab.ticket')).toHaveText('PL-7');
    await expect(projectList.tab(named).getByTestId('projects.tab.ticket')).toHaveCount(0);
    await expect(status(notStarted)).toHaveText('Not started');
    await expect(status(named)).toHaveText('Draft');
    // A draft without a title yet.
    await expect(status('New project')).toHaveText('Draft');
    await expect(status(between)).toHaveText('1 of 3 done');
    await expect(status(one)).toHaveText('Step b');
    // Every step in progress, in the plan's order.
    await expect(status(two)).toHaveText('Step a · Step c');
    await expect(status(all)).toHaveText('All steps done');
  });

  test('a tab’s status line is at most two lines, ellipsized, the badge beside it', async ({ people, projects, projectList }) => {
    const me = await people.signIn();
    const long = (id: string) => ({
      id,
      // 25 words, the most a plan's save takes.
      title: `Step ${id} ${Array.from({ length: 23 }, (_, index) => `word${index}`).join(' ')}`,
      status: 'in_progress' as const,
    });
    const short = makeUnique('Short');
    const shortId = await projects.make({ name: short, tasks: [step('a', 'in_progress')], members: [me.handle!] });
    const name = makeUnique('Long');
    const id = await projects.makeWithSession({ name, tasks: [long('a'), long('b')], members: [me.handle!] });
    await projects.place(id, { kind: 'question', title: 'Which lake?', text: '```question id=Q1\n```\n' });
    await projectList.open(shortId);

    const lines = async (step: Locator) =>
      step.evaluate((element) => {
        const style = getComputedStyle(element);
        return { lines: Math.round(element.clientHeight / parseFloat(style.lineHeight)), cut: element.scrollHeight > element.clientHeight };
      });
    const tab = projectList.tab(name);
    const line = tab.getByTestId('projects.tab.step');
    await expect(line).toHaveText(`${long('a').title} · ${long('b').title}`);
    await expect(line).toHaveAttribute('title', `${long('a').title} · ${long('b').title}`);
    await expect(tab.getByTestId('projects.tab.badge')).toHaveText('1');
    expect(await lines(line)).toEqual({ lines: 2, cut: true });
    expect(await line.evaluate((element) => getComputedStyle(element).webkitLineClamp)).toBe('2');
    // The badge stands beside the line, inside the tab.
    const badge = (await tab.getByTestId('projects.tab.badge').boundingBox())!;
    const box = (await tab.boundingBox())!;
    expect(badge.x + badge.width).toBeLessThanOrEqual(box.x + box.width);
    // A short line is one line, and nothing is cut.
    expect(await lines(projectList.tab(short).getByTestId('projects.tab.step'))).toEqual({ lines: 1, cut: false });
  });

  test('a tab stands on Chat’s list’s grid: its status icon centred 21.5 px in on its name’s first line however the name wraps, the name and the status line 34 px in, and its ticket id on one line', async ({
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    // Narrow whatever its random suffix: a name that fits stays on one line, so its width must not depend on the draw.
    const short = makeUnique('Sh', 3);
    const shortId = await projects.make({ name: short, ticket: 'PILOT-1207', tasks: [step('a', 'pending')], members: [me.handle!] });
    const long = makeUnique('A rather long project name that wraps over its lines');
    await projects.make({ name: long, ticket: 'PILOT-1207', tasks: [step('a', 'pending')], members: [me.handle!] });
    await projectList.open(shortId);
    await expect(projectList.statusIcon(long).root).toBeVisible();

    /** The tab read at each width from its own down by `span`, a pixel at a time: what does not hold at any of them. */
    const faults = (name: string, span: number) =>
      projectList.tab(name).evaluate((tab: HTMLElement, narrower) => {
        const part = (id: string) => tab.querySelector(`[data-testid="projects.tab.${id}"]`)!;
        const textOf = (element: Element) => {
          const range = document.createRange();
          range.selectNodeContents(element);
          return Array.from(range.getClientRects());
        };
        const found: string[] = [];
        const own = tab.getBoundingClientRect().width;
        let most = 0;
        for (let width = own; width >= own - narrower; width -= 1) {
          tab.style.width = `${width}px`;
          const left = tab.getBoundingClientRect().left;
          const words = textOf(part('name'));
          const first = words[0];
          most = Math.max(most, new Set(words.map((line) => line.top)).size);
          const icon = part('status-icon').getBoundingClientRect();
          const centre = icon.left + icon.width / 2 - left;
          const middle = icon.top + icon.height / 2;
          if (Math.abs(centre - 21.5) > 0.5) found.push(`${width}: the icon is centred ${centre}px in`);
          if (middle < first.top || middle > first.bottom) found.push(`${width}: the icon is off the name’s first line`);
          const lines = new Set(words.map((line) => Math.round(line.left - left)));
          if (lines.size !== 1 || !lines.has(34)) found.push(`${width}: the name’s lines start ${[...lines].join(', ')}px in`);
          const step = Math.round(part('step').getBoundingClientRect().left - left);
          if (step !== 34) found.push(`${width}: the status line starts ${step}px in`);
          if (icon.bottom > part('status').getBoundingClientRect().top + 2) found.push(`${width}: the icon reaches into the status line`);
          if (textOf(part('ticket')).length !== 1) found.push(`${width}: the ticket id wraps`);
          if (part('ticket').getBoundingClientRect().right > tab.getBoundingClientRect().right) found.push(`${width}: the ticket id leaves the tab`);
        }
        tab.style.width = '';
        return { found, most };
      }, span);

    expect(await faults(short, 0)).toEqual({ found: [], most: 1 });
    // Down to the narrowest the list stands, about 240px, the name breaking at another word every few pixels.
    const wrapped = await faults(long, 60);
    expect(wrapped.found).toEqual([]);
    expect(wrapped.most).toBeGreaterThan(2);
  });

  test('the groups’ chevrons and a draft’s text stand on the same grid, a finished tab’s text 21 px in, on the columns of a chat row’s status mark and title, in Chat’s list’s margins', async ({
    people,
    projects,
    projectList,
    shell,
    chatScreen,
    standaloneChats,
  }) => {
    const me = await people.signIn();
    const mine = await projects.make({ name: makeUnique('Mine'), members: [me.handle!] });
    const draft = makeUnique('Draft');
    await projects.make({ name: draft, state: 'draft', members: [me.handle!] });
    const done = makeUnique('Done');
    await projects.make({ name: done, state: 'finished', members: [me.handle!] });
    const chat = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    await projectList.open(mine);
    await projectList.group('finished').toggle.click();
    await expect(projectList.tab(done)).toBeVisible();

    /** How far in from the side column's left `locator`'s middle and its start stand. */
    const inSide = async (locator: Locator) => {
      const [side, box] = [(await shell.side.boundingBox())!, (await locator.boundingBox())!];
      return { centre: box.x + box.width / 2 - side.x, start: box.x - side.x };
    };
    /** How far in from the side column's left the text of the group's toggle starts. */
    const groupText = (toggle: Locator) =>
      toggle.evaluate((button) => {
        const text = Array.from(button.childNodes).find((node) => node.nodeType === Node.TEXT_NODE)!;
        const range = document.createRange();
        range.selectNodeContents(text);
        return range.getBoundingClientRect().left - button.closest('[data-testid="shell.side"]')!.getBoundingClientRect().left;
      });

    for (const group of ['others', 'finished'] as const) {
      const toggle = projectList.group(group).toggle;
      expect((await inSide(toggle.locator('svg.icon'))).centre).toBeCloseTo(21.5, 1);
      expect(await groupText(toggle)).toBeCloseTo(34, 0);
    }
    const tabText = (name: string) => [projectList.tabName(name), projectList.tab(name).getByTestId('projects.tab.step')];
    for (const part of tabText(draft)) expect((await inSide(part)).start).toBeCloseTo(34, 0);
    for (const part of tabText(done)) expect((await inSide(part)).start).toBeCloseTo(21, 0);
    const paneMargin = await shell.side.locator('.tabs-view').evaluate((pane) => getComputedStyle(pane).paddingBottom);

    // A chat row's mark and title on the same columns, its pane in the same margins.
    await chatScreen.open();
    const row = (part: string) => chatScreen.list.part(chat.chat.id, part);
    const [list, mark, title] = await Promise.all([chatScreen.list.root, row('mark'), row('title')].map(async (locator) => (await locator.boundingBox())!));
    expect(mark.x + mark.width / 2 - list.x).toBeCloseTo(21.5, 1);
    expect(title.x - list.x).toBeCloseTo(34, 0);
    expect(await chatScreen.list.root.locator('.cl-scroll').evaluate((pane) => getComputedStyle(pane).paddingBottom)).toBe(paneMargin);
  });

  test('the tab of the project on screen is the current one', async ({ people, projects, projectList }) => {
    const me = await people.signIn();
    const a = makeUnique('A');
    const aId = await projects.make({ name: a, members: [me.handle!] });
    const b = makeUnique('B');
    const bId = await projects.make({ name: b, members: [me.handle!] });
    await projectList.open(aId);

    await expect(projectList.tab(a)).toHaveAttribute('aria-current', 'page');
    await expect(projectList.tab(b)).not.toHaveAttribute('aria-current', 'page');
    await projectList.tab(b).click();
    await expect(projectList.tab(b)).toHaveAttribute('aria-current', 'page');
    await expect(projectList.tab(b)).toHaveAttribute('href', projectAddress(bId));
    await expect(projectList.tab(a)).not.toHaveAttribute('aria-current', 'page');
  });
});

test.describe('A finished project’s tab', () => {
  test.use({ timezoneId: 'Pacific/Kiritimati' });

  test('reads “Finished <date>” in the browser’s time zone, the full stamp its tooltip', async ({
    page,
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Finished');
    const id = await projects.make({ name, state: 'finished', members: [me.handle!] });
    const finishedAt = (await projects.list()).find((p) => p.id === id)!.finished_at!;
    await projectList.open(id);

    // UTC+14, so the stamp's hour differs from UTC's whenever it runs.
    const [day, stamp] = await page.evaluate((at) => {
      const timeZone = 'Pacific/Kiritimati';
      return [
        new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone }).format(new Date(at)),
        new Intl.DateTimeFormat('en-GB', { dateStyle: 'full', timeStyle: 'long', timeZone }).format(new Date(at)),
      ];
    }, finishedAt);
    const time = projectList.tab(name).locator('time');
    await expect(projectList.tab(name).getByTestId('projects.tab.status')).toHaveText(`Finished ${day}`);
    await expect(time).toHaveAttribute('title', stamp);
    await expect(time).toHaveAttribute('title', /GMT\+14/);
    await expect(time).toHaveAttribute('datetime', finishedAt);
  });
});

test.describe('The groups’ chevrons', () => {
  test('are remembered in the browser', async ({ page, people, projects, projectList }) => {
    const me = await people.signIn();
    const mine = await projects.make({ name: makeUnique('Mine'), members: [me.handle!] });
    await projectList.open(mine);
    const others = projectList.group('others');
    const finished = projectList.group('finished');

    await others.toggle.click();
    await page.reload();
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'true');
    await expect(finished.toggle).toHaveAttribute('aria-expanded', 'false');
    expect(await page.evaluate(() => JSON.parse(localStorage.getItem('pilot')!).chevrons)).toEqual({
      others: true,
      finished: false,
    });

    await others.toggle.click();
    await finished.toggle.click();
    await page.reload();
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(finished.toggle).toHaveAttribute('aria-expanded', 'true');
  });

  test('a group opens by itself while the project on screen is in it, and falls back when it leaves', async ({
    people,
    projects,
    projectList,
    projectHead,
  }) => {
    const me = await people.signIn();
    const mine = makeUnique('Mine');
    await projects.make({ name: mine, members: [me.handle!] });
    const other = makeUnique('Other');
    const otherId = await projects.make({ name: other, members: ['ada'] });
    const others = projectList.group('others');
    await projectList.open(otherId);

    await expect(others.toggle).toHaveAttribute('aria-expanded', 'true');
    await expect(projectList.tab(other, others.root)).toHaveAttribute('aria-current', 'page');

    await projectList.tab(mine).click();
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'false');

    // Opened by the person, it stays open whatever is on screen.
    await others.toggle.click();
    await projectList.tab(other).click();
    await expect(projectHead.name).toHaveText(other);
    await projectList.tab(mine).click();
    await expect(projectHead.name).toHaveText(mine);
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'true');
  });

  test('closed while its project is on screen, a group stays closed until another project comes on screen', async ({
    page,
    people,
    projects,
    projectList,
    projectHead,
  }) => {
    const me = await people.signIn();
    const mine = makeUnique('Mine');
    await projects.make({ name: mine, members: [me.handle!] });
    const other = makeUnique('Other');
    const otherId = await projects.make({ name: other, members: ['ada'] });
    const others = projectList.group('others');
    await projectList.open(otherId);

    await others.toggle.click();
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(others.root.getByTestId('projects.tab')).toHaveCount(0);

    await projectList.tab(mine).click();
    await expect(projectHead.name).toHaveText(mine);
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'false');
    await page.goBack();
    await expect(page).toHaveURL(projectAddress(otherId));
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'true');
  });
});

test.describe('A project’s address', () => {
  test('the bare address opens the project the browser remembers', async ({ page, people, projects, projectList, projectHead, shell }) => {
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

  test('the bare address opens the list’s first when the remembered project left the list', async ({
    page,
    people,
    projects,
    projectList,
    shell,
  }) => {
    const me = await people.signIn();
    const firstId = await projects.make({ name: makeUnique('First'), members: [me.handle!] });
    const leavingId = await projects.make({ name: makeUnique('Leaving'), members: [me.handle!] });
    await projectList.open(leavingId);
    await projects.transition(leavingId, 'archived');

    await shell.open('/');
    await expect(page).toHaveURL(projectAddress(firstId));
  });
});

test.describe('The archived projects', () => {
  test('open from the list’s menu, drawn as tabs, with a back arrow to the list', async ({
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

    await projectList.menuButton.click();
    await expect(projectList.menu).toBeVisible();
    await projectList.archivedItem.click();

    await expect(projectList.menu).toBeHidden();
    await expect(projectList.archived).toContainText('Archived');
    await expect(projectList.tab(mine)).toHaveCount(0);
    await expect(projectList.tab('Photo album', projectList.archived)).toBeVisible();
    await expect(projectList.tab(archived, projectList.archived).getByTestId('projects.tab.status')).toHaveText('Step a');

    await projectList.tab(archived).click();
    await expect(page).toHaveURL(projectAddress(archivedId));
    await expect(projectList.tab(archived)).toHaveAttribute('aria-current', 'page');

    await projectList.archivedBack.click();
    await expect(projectList.archived).toBeHidden();
    await expect(projectList.head).toHaveText('Projects');
    await expect(projectList.tab(mine, projectList.mine)).toBeVisible();
  });
});

test.describe('Refetching', () => {
  test('the list reads the record again when the window comes back into focus, the stream down', async ({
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
  test('the centre reads “No projects yet”', async ({ page, people, projects, projectList, shell }) => {
    await people.signIn();
    // The worker's database is never reset: every project it lists archived at once, brought back after.
    const archived = await projects.archiveListed();
    try {
      await shell.open('/');
      await expect(projectList.empty).toHaveText('No projects yet');
      await expect(shell.centre.getByTestId('projects.empty')).toBeVisible();
      await expect(projectList.tabs).toHaveCount(0);
      await expect(page).toHaveURL('/');
    } finally {
      await projects.bringBack(archived);
    }
  });
});
