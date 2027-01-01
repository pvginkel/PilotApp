/**
 * The app in the shell's frame, where the two meet: a press on an entry of the shell's navigation, which leads where the
 * app says (src/hooks/use-entry-presses.test.ts has each way), the title of the browser's tab, a page of the app's that
 * somebody opens by itself, and the one press that writes at a time over both pages.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { makeUnique } from '../support/helpers';
import { historyLength, typeHash } from '../support/history';
import { holdAnswers } from '../support/network';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import { UsagePage } from '../support/page-objects/usage-page';
import { projectAddress } from '../support/projects';

const BY_PROJECT = 't=qw&by=project&m=cost.sum&col=none';

/** An entry of the shell's navigation, a link to where the person was in it last. */
const entry = (page: Page, name: 'Projects' | 'Chat' | 'Dashboard') => topPage(page).getByTestId('shell.entries').getByRole('link', { name });

/** Marks what is drawn in `root`, which one drawn anew doesn't have. */
const mark = (root: Locator) => root.evaluate((element) => void (element.dataset.marked = 'yes'));

test('a press on each entry of the shell’s navigation leads to its screen, one entry more in the history, the project behind it there as it was left, also over Back; the browser’s tab has Pilot’s title', { tag: ['@core', '@flow'] }, async ({
  page,
  people,
  projects,
  shell,
  timeline,
  chatScreen,
  dashboard,
}) => {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Framed'), members: [me.handle!] });
  await timeline.open(project);
  await mark(timeline.root);
  await expect(page).toHaveTitle('Pilot - AI powered work orchestration');
  const entries = await historyLength(page);

  await entry(page, 'Chat').click();
  await expect(chatScreen.title).toHaveText('New chat');
  await expect(page).toHaveURL('/projects/chat/new');
  await expect(shell.projectsTab).toHaveAttribute('href', projectAddress(project));
  await entry(page, 'Dashboard').click();
  await expect(dashboard.screen).toBeVisible();
  await expect(page).toHaveURL('/projects/dashboard');
  await expect(shell.projectsTab).toHaveAttribute('href', projectAddress(project));
  await entry(page, 'Projects').click();
  await expect(page).toHaveURL(projectAddress(project));
  await expect(timeline.root).toBeVisible();
  await expect(timeline.root).toHaveAttribute('data-marked', 'yes');
  expect(await historyLength(page)).toBe(entries + 3);

  for (const address of ['/projects/dashboard', '/projects/chat/new', projectAddress(project)]) {
    await page.goBack();
    await expect(page).toHaveURL(address);
  }
  await expect(timeline.root).toBeVisible();
  await expect(timeline.root).toHaveAttribute('data-marked', 'yes');
});

test('after an old address behind a project’s, opened or typed, each entry’s own link leads to its screen, Projects’ to that project', { tag: '@flow' }, async ({
  page,
  people,
  projects,
  timeline,
  chatScreen,
  dashboard,
}) => {
  const me = await people.signIn();
  const before = await projects.make({ name: makeUnique('Before'), members: [me.handle!] });
  const project = await projects.make({ name: makeUnique('Behind'), members: [me.handle!] });
  await timeline.open(before);
  await expect(entry(page, 'Projects')).toHaveAttribute('href', projectAddress(before));

  await page.goto(`${projectAddress(project)}#dash/t1/${BY_PROJECT}`);
  await expect(dashboard.byHeading).toHaveText('Project');
  await expect(entry(page, 'Dashboard')).toHaveAttribute('href', dashboardAddress(BY_PROJECT));
  await expect(entry(page, 'Chat')).toHaveAttribute('href', '/projects/chat');
  await expect(entry(page, 'Projects')).toHaveAttribute('href', projectAddress(project));

  await timeline.open(before);
  await typeHash(page, '#chat/new');
  await expect(chatScreen.title).toHaveText('New chat');
  await expect(entry(page, 'Chat')).toHaveAttribute('href', '/projects/chat/new');
  await expect(entry(page, 'Projects')).toHaveAttribute('href', projectAddress(before));
});

test('a page of the app’s that is opened by itself comes to the same address under the shell, with one load more', { tag: '@platform' }, async ({ page, people, projects, timeline, chatScreen }) => {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('By itself'), members: [me.handle!] });
  const loads: string[] = [];
  page.on('request', (request) => {
    if (request.isNavigationRequest() && request.frame().parentFrame() === null) loads.push(new URL(request.url()).pathname);
  });

  await page.goto(`/ui${projectAddress(project)}`, { waitUntil: 'commit' });
  await expect(page).toHaveURL(projectAddress(project));
  await expect(timeline.root).toBeVisible();
  expect(loads).toEqual([`/ui${projectAddress(project)}`, projectAddress(project)]);

  await page.goto('/ui/projects/chat/new', { waitUntil: 'commit' });
  await expect(page).toHaveURL('/projects/chat/new');
  await expect(chatScreen.title).toHaveText('New chat');
  expect(loads).toHaveLength(4);
});

test('one press that writes is under way at a time over the app and the shell: while one of a project’s waits, a press on the ring’s does nothing, and the other way round', { tag: '@wire' }, async ({
  page,
  people,
  projects,
  projectHead,
  controller,
}) => {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('One press'), members: [me.handle!] });
  await controller.usage({ seven_day: 0.62, five_hour: 0.1 });
  await projectHead.open(project);
  const ring = new UsagePage(topPage(page));
  const asked: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST') asked.push(new URL(request.url()).pathname);
  });
  const TRANSITIONS = `/api/projects/ui/projects/${project}/transitions`;
  const OVERRULES = '/api/projects/ui/quota-overrules';

  // By the keyboard, since past eight seconds the connection's tint lies over a page and takes every click.
  await ring.ring.press('Enter');
  const flipped = await holdAnswers(page, TRANSITIONS);
  await projectHead.autopilot.press('Enter');
  await expect.poll(() => asked).toContain(TRANSITIONS);
  await ring.extension.press('Enter');
  await flipped();
  await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
  expect(asked).not.toContain(OVERRULES);
  await expect(ring.extension).toHaveAttribute('aria-pressed', 'false');

  asked.length = 0;
  const given = await holdAnswers(page, OVERRULES);
  await ring.extension.press('Enter');
  await expect.poll(() => asked).toContain(OVERRULES);
  await projectHead.autopilot.press('Enter');
  await given();
  await expect(ring.extension).toHaveAttribute('aria-pressed', 'true');
  expect(asked).not.toContain(TRANSITIONS);
  await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
});
