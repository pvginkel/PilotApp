/**
 * The app in the shell's frame, where the two meet: a press on an entry of the shell's navigation, which leads where the
 * app says (src/hooks/use-entry-presses.test.ts has each way), the title of the browser's tab, a page of the app's that
 * somebody opens by itself, the theme, the size, the signed-in person and whether a phone's keyboard is up, which the
 * app's page has of the shell, the keys that the app leaves to the shell, and the one press that writes at a time over both
 * pages.
 */

import { randomUUID } from 'node:crypto';
import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { makeUnique } from '../support/helpers';
import { historyLength, typeHash } from '../support/history';
import { holdAnswers } from '../support/network';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import { UsagePage } from '../support/page-objects/usage-page';
import { projectAddress } from '../support/projects';

const PHONE = { width: 390, height: 844 };
/** A confirmation that auto pilot would take, so that it asks as it turns on. */
const CONFIRMATION = '```decision id=C1\ntype: confirmation\nproposal: Pack the tent\nbecause: auto-pilot-off\n```\n';
const BY_PROJECT = 't=qw&by=project&m=cost.sum&col=none';

/** From the next load on the shell's page has a title of its own that is not the app's, as which it is served. */
const giveTheShellItsOwnTitle = (page: Page) =>
  page.addInitScript(() => {
    // The page is read whole by then, and its script, which takes the title for the shell's own, hasn't run.
    if (window.parent === window) document.addEventListener('readystatechange', () => (document.title = 'The shell’s own'), { once: true });
  });

/** Marks what is drawn in `root`, which one drawn anew doesn't have. */
const mark = (root: Locator) => root.evaluate((element) => void (element.dataset.marked = 'yes'));

test('a press on each entry of the shell’s navigation leads to its screen, one entry more in the history, the project behind it there as it was left, also over Back; the browser’s tab has the title that the app gives it', { tag: ['@core', '@flow'] }, async ({
  page,
  people,
  projects,
  around,
  timeline,
  chatScreen,
  dashboard,
}) => {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Framed'), members: [me.handle!] });
  await giveTheShellItsOwnTitle(page);
  await timeline.open(project);
  await mark(timeline.root);
  await expect(page).toHaveTitle('Pilot - AI powered work orchestration');
  const entries = await historyLength(page);

  await around.chatEntry.click();
  await expect(chatScreen.title).toHaveText('New chat');
  await expect(page).toHaveURL('/projects/chat/new');
  await expect(around.projectsEntry).toHaveAttribute('href', projectAddress(project));
  await around.dashboardEntry.click();
  await expect(dashboard.screen).toBeVisible();
  await expect(page).toHaveURL('/projects/dashboard');
  await expect(around.projectsEntry).toHaveAttribute('href', projectAddress(project));
  await around.projectsEntry.click();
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
  around,
  timeline,
  chatScreen,
  dashboard,
}) => {
  const me = await people.signIn();
  const before = await projects.make({ name: makeUnique('Before'), members: [me.handle!] });
  const project = await projects.make({ name: makeUnique('Behind'), members: [me.handle!] });
  await timeline.open(before);
  await expect(around.projectsEntry).toHaveAttribute('href', projectAddress(before));

  await page.goto(`${projectAddress(project)}#dash/t1/${BY_PROJECT}`);
  await expect(dashboard.byHeading).toHaveText('Project');
  await expect(around.dashboardEntry).toHaveAttribute('href', dashboardAddress(BY_PROJECT));
  await expect(around.chatEntry).toHaveAttribute('href', '/projects/chat');
  await expect(around.projectsEntry).toHaveAttribute('href', projectAddress(project));

  await timeline.open(before);
  await typeHash(page, '#chat/new');
  await expect(chatScreen.title).toHaveText('New chat');
  await expect(around.chatEntry).toHaveAttribute('href', '/projects/chat/new');
  await expect(around.projectsEntry).toHaveAttribute('href', projectAddress(before));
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

/** From the next load on the app's page has in `data-first` how it stood at the first frame of the window's that it could be seen in. */
const noteTheFirst = (page: Page) =>
  page.addInitScript(() => {
    if (window.parent !== window) return;
    const look = () => {
      const frame = document.querySelector<HTMLIFrameElement>('[data-testid="shell.frame.projects"]');
      if (frame === null || getComputedStyle(frame).visibility === 'hidden') {
        requestAnimationFrame(look);
        return;
      }
      const { dataset, style } = frame.contentDocument!.documentElement;
      dataset.first = `${dataset.theme} ${style.getPropertyValue('--zoom')}`;
    };
    requestAnimationFrame(look);
  });

/** `root` fills the shell's frame, with nothing to scroll. */
async function fillsItsFrame(page: Page, root: Locator): Promise<void> {
  const room = (await topPage(page).getByTestId('shell.frame.projects').boundingBox())!;
  for (const side of ['x', 'y', 'width', 'height'] as const) await expect.poll(async () => (await root.boundingBox())![side]).toBeCloseTo(room[side], 0);
  expect(
    await page.evaluate(() => {
      window.scrollTo(10_000, 10_000);
      return [scrollX, scrollY];
    }),
  ).toEqual([0, 0]);
}

test('a theme and a size picked in the shell’s menu are the app’s at once, and after a reload from the first moment that it is seen, the app filling its frame, off a phone and on one', { tag: ['@persist'] }, async ({
  page,
  people,
  shell,
  around,
}) => {
  await people.signIn();
  await shell.open();
  const html = page.locator('html');
  const root = page.getByTestId('app-shell.root');
  await expect(html).toHaveAttribute('data-theme', 'light');
  await expect(html).toHaveCSS('zoom', '1');

  await around.user.click();
  await around.theme.selectOption('dark');
  await expect(html).toHaveAttribute('data-theme', 'dark');
  await expect(page.locator('body')).toHaveCSS('background-color', 'rgb(3, 7, 17)');
  await around.size.focus();
  await page.keyboard.press('End');
  await expect(html).toHaveCSS('zoom', '1.1');
  await fillsItsFrame(page, root);

  await noteTheFirst(page);
  await shell.open();
  await expect(html).toHaveAttribute('data-first', 'dark 1.1');
  await fillsItsFrame(page, root);
  const side = (await shell.side.boundingBox())!;
  expect(side.y + side.height).toBeCloseTo(page.viewportSize()!.height, 0);

  await page.setViewportSize(PHONE);
  await shell.open();
  await expect(shell.home).toBeVisible();
  await expect(around.tabs).toBeVisible();
  await fillsItsFrame(page, root);
});

test('the signed-in person is whom the shell names, and where Core says something else of them the open app has it too', { tag: '@flow' }, async ({
  page,
  people,
  controller,
  chatScreen,
  standaloneChats,
}) => {
  const subject = randomUUID();
  await page.clock.install();
  await people.signIn({ subject, name: 'Ada Example' });
  const env = makeUnique('env').toLowerCase();
  await controller.addEnvironment(env, 'example/Camp');
  const { chat } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Which tent do we take?'));
  await chatScreen.open();
  await chatScreen.list.row(chat.id).click();
  const mine = chatScreen.chat.messageEnds.locator('.avatar');
  await expect(mine).toHaveAttribute('title', 'Ada Example');

  // The shell reads the person again as its page comes back into view after a while.
  await people.firstSignIn({ subject, name: 'Ada of the Harbour' });
  await page.clock.fastForward(6 * 60_000);
  await topPage(page).evaluate(() => document.dispatchEvent(new Event('visibilitychange', { bubbles: true })));
  await expect(mine).toHaveAttribute('title', 'Ada of the Harbour');
});

test('a project’s own tab line on a phone gives way to the keyboard by the shell’s word, and the chat has its room', { tag: '@platform' }, async ({
  page,
  people,
  projects,
  timeline,
  phoneTabs,
  chat,
}) => {
  const KEYBOARD = 320;
  await page.setViewportSize(PHONE);
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Keyboard'), members: [me.handle!] });
  await timeline.open(project);
  await phoneTabs.tab('chat').click();
  await chat.field.click();
  await expect(phoneTabs.root).toBeVisible();

  // Headless there is no keyboard, for which a phone's browser makes the page shorter.
  await page.setViewportSize({ ...PHONE, height: PHONE.height - KEYBOARD });
  await expect(phoneTabs.root).toHaveCount(0);
  const foot = async () => {
    const { y, height } = (await page.getByTestId('project.phone-page').boundingBox())!;
    return y + height;
  };
  await expect.poll(foot).toBeCloseTo(PHONE.height - KEYBOARD, 0);
  await page.setViewportSize(PHONE);
  await expect(phoneTabs.root).toBeVisible();

  // As short, and nobody types: no keyboard.
  await chat.field.blur();
  await page.setViewportSize({ ...PHONE, height: PHONE.height - KEYBOARD });
  await expect.poll(foot).toBeLessThan(PHONE.height - KEYBOARD - 1);
  await expect(phoneTabs.root).toBeVisible();
});

test('? in the app opens the shell’s list of keys, over a dialog of the app’s too, whose Esc closes the list first; in a text field it is a letter', { tag: '@flow' }, async ({
  page,
  people,
  projects,
  projectHead,
  timeline,
  chat,
  around,
}) => {
  const me = await people.signIn();
  const project = await projects.makeWithSession({ name: makeUnique('Keys'), members: [me.handle!] });
  await projects.place(project, { kind: 'confirmation', title: 'Pack the tent?', text: CONFIRMATION });
  await timeline.open(project);
  await chat.field.click();
  await page.keyboard.press('?');
  await expect(chat.field).toHaveText('?');
  await expect(around.keys).toHaveCount(0);

  await projectHead.autopilot.click();
  const dialog = page.getByTestId('project.autopilot-dialog');
  await expect(dialog).toBeVisible();
  await page.keyboard.press('?');
  await expect(around.keys).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(around.keys).toHaveCount(0);
  await expect(dialog).toBeVisible();
  // The focus comes back into the app's frame a moment after the list is gone.
  await expect(topPage(page).getByTestId('shell.frame.projects')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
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
