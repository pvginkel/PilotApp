/**
 * A press on the shell's bar over what is open in the app's frame (D453, D505): it closes each thing that closes at a press
 * outside it and does its own work in the bar, where one on a toast closes nothing; and under a modal dialog of the app's
 * the bar is dimmed, and a press there is one beside the dialog and nothing else. What tells the presses apart, and what
 * closes nothing, are pilot-ui's page-around.browser.test.tsx's, and the dimmed page Core's wants.spec.ts's.
 */

import type { Locator, Page } from '@playwright/test';
import { askOf } from '../support/ask';
import { allowClipboard } from '../support/clipboard';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { makeUnique } from '../support/helpers';
import { historyLength } from '../support/history';
import { sessionLogAddress } from '../support/page-objects/session-log-page';
import { projectAddress } from '../support/projects';

const PLAN = [{ id: 'a', title: 'Pick the tent', status: 'in_progress' as const }];
/** A confirmation that auto pilot would take, so that it asks as it turns on. */
const CONFIRMATION = '```decision id=C1\ntype: confirmation\nproposal: Pack the tent\nbecause: auto-pilot-off\n```\n';

/** A press on the middle of a part of the bar, whatever lies over it. */
async function pressAt(page: Page, part: Locator): Promise<void> {
  const { x, y, width, height } = (await part.boundingBox())!;
  await page.mouse.click(x + width / 2, y + height / 2);
}

/** The app's frame has the focus again, so that the next key is the app's. */
const focusIsBack = (page: Page) => expect(topPage(page).getByTestId('shell.frame.projects')).toBeFocused();

test('a press on the bar closes a menu, a popover and a question that are open in the app, and does its own work there too; one on a toast closes none', { tag: '@flow' }, async ({
  page,
  context,
  people,
  projects,
  projectHead,
  projectList,
  around,
}) => {
  const me = await people.signIn();
  const name = makeUnique('Pressed');
  const project = await projects.make({ name, members: [me.handle!], tasks: PLAN });
  await allowClipboard(context);
  await projectHead.open(project);

  await projectHead.menuButton.click();
  await expect(projectHead.menu).toBeVisible();
  await around.user.click();
  await expect(projectHead.menu).toHaveCount(0);
  await expect(around.profileMenu).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(around.profileMenu).toHaveCount(0);
  await focusIsBack(page);

  // On a toast, which the link's press raised, and on the bar where nothing takes a press.
  await projectHead.step.click();
  await projectHead.planStep('Pick the tent').link.click();
  await around.toasts.getByText('Link copied').click();
  await focusIsBack(page);
  await expect(projectHead.plan).toBeVisible();
  await around.topBar.click({ position: { x: 600, y: 20 } });
  await expect(projectHead.plan).toHaveCount(0);

  await projectList.statusIcon(name).root.click();
  await expect(projectList.pauseAsk.root).toBeVisible();
  await around.chatEntry.click();
  await expect(projectList.pauseAsk.root).toHaveCount(0);
  await expect(page).toHaveURL('/projects/chat/new');
  expect((await projects.head(project)).status).not.toBe('paused');
});

test('the Environments popup closes at a press on the bar with the row’s menu and its question over it, and the session log at one on an entry, which leads there', { tag: '@flow' }, async ({
  page,
  people,
  projects,
  controller,
  chatScreen,
  sessionLog,
  timeline,
  around,
}) => {
  const me = await people.signIn();
  const env = makeUnique('env').toLowerCase();
  await controller.addEnvironment(env, 'example/Example', { name: env, status: 'running' });
  await chatScreen.open();
  const popup = chatScreen.popup;
  const ask = askOf(page, 'chats.envs.popup.env.menu.restart.ask');
  for (const over of [popup.root, popup.menu, ask.root]) {
    await chatScreen.list.envs.click();
    await popup.env(env).hover();
    if (over !== popup.root) await popup.more(env).click();
    if (over === ask.root) await popup.menuItem('restart').click();
    await expect(over).toBeVisible();
    await around.user.click();
    await expect(popup.root).toHaveCount(0);
    await expect(over).toHaveCount(0);
    await expect(around.profileMenu).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(around.profileMenu).toHaveCount(0);
  }

  const project = await projects.make({ name: makeUnique('Logged'), members: [me.handle!] });
  const work = await projects.startWork(project, { title: 'Surveying the sites', brief: 'Survey the sites.', cwd: '/work/Example' });
  await timeline.open(project);
  const entries = await historyLength(page);
  await timeline.item(work).work.sessionLog.click();
  await expect(page).toHaveURL(sessionLogAddress(project, work));
  await expect(sessionLog.overlay).toBeVisible();
  await around.user.click();
  await expect(sessionLog.overlay).toHaveCount(0);
  await expect(page).toHaveURL(projectAddress(project));
  // The log gave the focus back in the app's page, and not out of the bar's menu.
  await expect(around.profileMenu).toBeVisible();
  await expect(around.profileItem).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(around.profileMenu).toHaveCount(0);

  await timeline.item(work).work.sessionLog.click();
  await expect(page).toHaveURL(sessionLogAddress(project, work));
  await expect(sessionLog.overlay).toBeVisible();
  await around.dashboardEntry.click();
  await expect(page).toHaveURL('/projects/dashboard');
  await page.goBack();
  await expect(page).toHaveURL(projectAddress(project));
  await expect(timeline.root).toBeVisible();
  await expect(sessionLog.overlay).toHaveCount(0);
  expect(await historyLength(page)).toBe(entries + 1);
});

test('under the app’s dialogs the bar is dimmed, and a press there closes the dialog and does nothing else: auto pilot’s question is answered No, and Finish does nothing', { tag: ['@wire'] }, async ({
  page,
  people,
  projects,
  projectHead,
  timeline,
  around,
}) => {
  const me = await people.signIn();
  const project = await projects.makeWithSession({ name: makeUnique('Dimmed'), members: [me.handle!] });
  const asked = await projects.place(project, { kind: 'confirmation', title: 'Pack the tent?', text: CONFIRMATION });
  await timeline.open(project);
  await expect(around.dimmed).toHaveCount(0);

  await projectHead.autopilot.click();
  await expect(projectHead.autopilotDialog.root).toBeVisible();
  await expect(around.dimmed).toBeVisible();
  // As dark as the app's own page is under the dialog.
  const shade = (layer: Locator) => layer.evaluate((element) => getComputedStyle(element).backgroundColor);
  expect(await shade(around.dimmed)).toBe(await shade(page.getByTestId('project.autopilot-dialog.backdrop')));
  await pressAt(page, around.chatEntry);
  await expect(projectHead.autopilotDialog.root).toHaveCount(0);
  await expect(around.dimmed).toHaveCount(0);
  await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
  expect(await projects.head(project)).toMatchObject({ autopilot: true, autopilot_may_take: 1 });
  expect((await projects.block(project, asked)).answer).toBeNull();

  await projectHead.choose('finish');
  await expect(projectHead.dialog('finish').root).toBeVisible();
  await expect(around.dimmed).toBeVisible();
  await pressAt(page, around.user);
  await expect(projectHead.dialog('finish').root).toHaveCount(0);
  await expect(around.dimmed).toHaveCount(0);
  await expect(around.profileMenu).toHaveCount(0);
  await expect(page).toHaveURL(projectAddress(project));
  expect((await projects.head(project)).state).toBe('open');
  await expect(projectHead.menuButton).toBeFocused();
});

test.describe('On a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('a tap on the bar over the home drops a tile’s question and opens the avatar’s menu', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectList,
    shell,
    around,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Tapped');
    await projects.make({ name, members: [me.handle!], tasks: PLAN });
    await shell.open();
    const icon = projectList.statusIcon(name, shell.homeList).root;
    await icon.tap();
    await expect(projectList.pauseAsk.root).toBeVisible();
    await around.user.tap();
    await expect(projectList.pauseAsk.root).toHaveCount(0);
    await expect(around.profileMenu).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(around.profileMenu).toHaveCount(0);
  });
});
