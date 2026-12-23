/**
 * The environment picker's folder screen, the start at the folder's pick and what a pick yields
 * (F176.6 to F176.9, F176.11, F176.14, F179.2): a pick of an environment on New chat's picker reads
 * its folders at once, whatever its status, and starts nothing. The folder screen opens at once,
 * two skeleton rows, production's Skeleton pulsing under reduced motion too, standing for the read
 * alone; then the folders by the cwd rule, or the pick taken at once where the read gives one. A
 * read that fails is one line, "Failed: <reason>", with no Retry, a pick again reading it again.
 * Leaving the screen, or a stream that comes up again while it shows, starts nothing. The pick of
 * a folder, or the one folder taken at once, is Pilot's start for a person, a running
 * environment's as a stopped one's, which stamps its use (POST /api/environments/<env_id>/start;
 * the backend suite pins the stamp). A pick yields the environment and the folder, which the bare
 * page puts under "New chat" in their one form, the name following the fleet; or Pilot.
 *
 * The worker's fleet holds what its earlier specs left there, so a spec names its environments
 * uniquely.
 */

import type { Locator, Page, Request } from '@playwright/test';
import { cssColour } from '../support/contrast';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitForUiState } from '../support/helpers';

const PHONE = { width: 390, height: 844 };

/** A unique id for a spec's environment, lower-case. */
const envId = () => makeUnique('env').toLowerCase();

/** The path of Pilot's start for a person of the environment. */
const startPath = (id: string) => `/api/environments/${id}/start`;

/** The environments whose start the page asks from now on, in order. */
function starts(page: Page): string[] {
  const asked: string[] = [];
  page.on('request', (request: Request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() === 'POST' && /^\/api\/environments\/[^/]+\/start$/.test(path)) asked.push(path.split('/')[3]);
  });
  return asked;
}

/** The answer to the start of the environment that `act` sets off. */
async function startAnswered(page: Page, id: string, act: () => Promise<void>): Promise<{ env_id: string; state: string }> {
  const answer = page.waitForResponse((response) => response.request().method() === 'POST' && new URL(response.url()).pathname === startPath(id));
  await act();
  return (await (await answer).json()) as { env_id: string; state: string };
}

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

/** The element's opacity as the page draws it now, an animation's frame included. */
const opacity = (locator: Locator) => locator.evaluate((element) => getComputedStyle(element).opacity);

test.describe('The folder screen', () => {
  test("a running environment's pick reads its folders by the cwd rule and starts nothing; a press picks one, which starts it", { tag: '@core' }, async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: `${id}-Named` });
    await controller.setFolders(id, ['Example', 'Example/bot', '/opt/tools']);
    await chatScreen.open();
    const picker = chatScreen.picker;
    const asked = starts(page);

    await picker.env(id).click();

    // The head the arrow back and the environment's name, its id the tooltip; KubeCoder's line.
    await expect(picker.title).toHaveText(`${id}-Named`);
    await expect(picker.title).toHaveAttribute('title', id);
    await expect(picker.back).toHaveAttribute('aria-label', 'Back to the environments');
    await expect(picker.folders.locator('.ep-cwd-line')).toHaveText('Pick the folder to launch in');
    await expect(picker.find).toBeHidden();
    await expect(picker.folderList).toBeFocused();

    // Each by the cwd rule in mono, its full path the tooltip; a press highlights none.
    await expect(picker.folderRows).toHaveText(['Example', 'Example/bot', '/opt/tools']);
    await expect(picker.folderRows.nth(1)).toHaveAttribute('title', '/work/Example/bot');
    await expect(picker.folderRows.nth(2)).toHaveAttribute('title', '/opt/tools');
    await expect(picker.folderRows.first().locator('.ep-name')).toHaveClass(/mono/);
    await expect(picker.highlighted()).toHaveCount(0);
    expect(asked).toEqual([]);

    // A press picks the environment with the folder: the page form gone, the pick under "New chat", its start asked.
    expect(await startAnswered(page, id, () => picker.folder('/work/Example/bot').click())).toMatchObject({ env_id: id, state: 'running' });
    await expect(picker.root).toHaveCount(0);
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.lineEnv).toHaveText(`${id}-Named`);
    await expect(chatScreen.lineFolder).toHaveText('Example/bot');
    await expect(chatScreen.line).toHaveAttribute('title', `${id}-Named · Example/bot`);
    await expect(chatScreen.line).not.toContainText('·');
    expect(asked).toEqual([id]);
  });

  test('a read that finds no folder but the configured one takes the pick at once, the screen not staying, and starts the environment then', async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Solo', { name: id, status: 'stopped' });
    await controller.settleStarts(id, null);
    await controller.setFolders(id, []);
    await chatScreen.open();
    const asked = starts(page);

    const landed = waitForUiState(page, 'env-picker.folders', 'ready');
    const answer = await startAnswered(page, id, () => chatScreen.picker.env(id).click());
    expect((await landed).metadata).toEqual({ env_id: id, outcome: 'picked' });
    expect(answer).toMatchObject({ env_id: id, state: 'accepted' });
    await expect(chatScreen.picker.root).toHaveCount(0);
    await expect(chatScreen.lineEnv).toHaveText(id);
    await expect(chatScreen.lineFolder).toHaveText('Solo');
    expect(asked).toEqual([id]);
    expect(await controller.status(id)).toBe('starting');
  });

  test("a stopped environment's pick reads its folders at once: two skeleton rows, pulsing under reduced motion, for the read alone, then its folders; it starts nothing", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id, status: 'stopped' });
    await controller.setFolders(id, ['Example', 'ExampleSpecs']);
    await controller.holdFolders(id);
    await chatScreen.open();
    const picker = chatScreen.picker;
    const asked = starts(page);

    await picker.env(id).click();

    // Production's Skeleton, still pulsing: each row's icon and bar fade in and out; no words of the environment's status.
    await expect(picker.skeleton).toHaveCount(2);
    await expect(picker.folderList).toHaveAttribute('aria-busy', 'true');
    const bars = picker.skeleton.locator('.animate-pulse');
    await expect(bars).toHaveCount(4);
    for (const bar of await bars.all()) {
      await expect(bar).toHaveCSS('animation-name', 'pulse');
      const first = await opacity(bar);
      await expect.poll(() => opacity(bar)).not.toBe(first);
    }
    await expect(picker.folders).toHaveText('Pick the folder to launch in');

    // Once the read answers, its folders, the environment still stopped.
    await controller.holdFolders(id, false);
    await expect(picker.folderRows).toHaveText(['Example', 'ExampleSpecs']);
    await expect(picker.skeleton).toHaveCount(0);
    await expect(picker.folderList).toHaveAttribute('aria-busy', 'false');
    expect(asked).toEqual([]);
    expect(await controller.status(id)).toBe('stopped');
  });

  test('a stream that comes up again while the screen shows, and the arrow back to the list, start nothing', async ({
    people,
    controller,
    chatScreen,
    outage,
    deploymentSse,
    page,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id, status: 'stopped' });
    await controller.setFolders(id, ['Example', 'ExampleSpecs']);
    await controller.holdFolders(id);
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    const picker = chatScreen.picker;
    const asked = starts(page);

    await picker.env(id).click();
    await expect(picker.skeleton).toHaveCount(2);
    await outage.drop();
    await expect.poll(async () => (await deploymentSse.getStatus()).isConnected).toBe(false);
    await outage.end();
    await expect.poll(async () => (await deploymentSse.getStatus()).isConnected).toBe(true);
    await controller.holdFolders(id, false);
    await expect(picker.folderRows).toHaveText(['Example', 'ExampleSpecs']);

    await picker.back.click();
    await expect(picker.title).toHaveText('Environment');
    await expect(picker.find).toBeFocused();
    expect(asked).toEqual([]);
    expect(await controller.status(id)).toBe('stopped');
  });

  test("a read that fails says the controller's title in one line, with no Retry; the arrow back and a pick again read it again", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id, status: 'stopped' });
    await controller.setFolders(id, ['Example', 'ExampleSpecs']);
    await controller.unreadable(id);
    await chatScreen.open();
    const picker = chatScreen.picker;
    const asked = starts(page);

    await picker.env(id).click();
    await expect(picker.failed).toHaveText(`Failed: environment '${id}' not found`);
    await expect(picker.failed).toHaveCSS('color', await cssColour(page, 'hsl(var(--destructive-text))'));
    await expect(picker.failed.locator('svg.icon')).toHaveCount(1);
    await expect(picker.skeleton).toHaveCount(0);
    await expect(picker.folders.getByRole('button')).toHaveCount(0);
    await expect(chatScreen.line).toBeEmpty();

    // The arrow back to the list, and a pick of it reading it again.
    await picker.back.click();
    await expect(picker.title).toHaveText('Environment');
    await expect(picker.find).toBeFocused();
    await controller.unreadable(id, false);
    await picker.env(id).click();
    await expect(picker.folderRows).toHaveText(['Example', 'ExampleSpecs']);
    expect(asked).toEqual([]);
  });

  test('while the controller does not answer, a pick fails at once in those words', async ({ people, controller, chatScreen, deploymentSse }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id });
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();
    await expect(chatScreen.picker.env(id)).toBeVisible();

    await controller.outage(true);
    await chatScreen.picker.env(id).click();
    await expect(chatScreen.picker.failed).toHaveText('Failed: the controller does not answer');
  });

  test("its keys: Enter's pick highlights the first folder once they show, ↓ ↑ and Enter pick, Esc goes back", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id });
    await controller.setFolders(id, ['Example', 'ExampleSpecs', 'Other']);
    await chatScreen.open();
    const modal = chatScreen.modal;

    await chatScreen.list.newChat.click();
    await page.keyboard.type(id);
    await expect(modal.highlighted()).toHaveAttribute('data-env-id', id);
    await page.keyboard.press('Enter');
    await expect(modal.highlighted()).toHaveText('Example');
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('ArrowDown');
    await expect(modal.highlighted()).toHaveText('Other');
    await page.keyboard.press('ArrowUp');
    await expect(modal.highlighted()).toHaveText('ExampleSpecs');

    // Esc goes back to the list as it was left, the modal open.
    await page.keyboard.press('Escape');
    await expect(modal.root).toBeVisible();
    await expect(modal.title).toHaveText('Environment');
    await expect(modal.find).toBeFocused();
    await expect(modal.find).toHaveValue(id);

    await page.keyboard.press('Enter');
    await expect(modal.highlighted()).toHaveText('Example');
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Enter');
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.lineFolder).toHaveText('ExampleSpecs');
  });
});

test.describe("A pick's line under \"New chat\"", () => {
  test("shows Pilot or the environment and the folder, another pick being New chat's", async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id });
    await chatScreen.open();

    await chatScreen.picker.pilot.click();
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await expect(chatScreen.line).toHaveAttribute('title', 'Pilot');
    await expect(chatScreen.line.locator('svg.icon')).toHaveCount(1);

    await chatScreen.list.newChat.click();
    await chatScreen.modal.env(id).click();
    await expect(chatScreen.modal.root).toHaveCount(0);
    await expect(chatScreen.linePilot).toHaveCount(0);
    await expect(chatScreen.lineEnv).toHaveText(id);
    await expect(chatScreen.lineFolder).toHaveText('Example');
  });

  test('takes a rename at once, an id with no name standing in mono', async ({ people, controller, chatScreen, deploymentSse }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: null });
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();

    await chatScreen.picker.env(id).click();
    await expect(chatScreen.lineEnv).toHaveText(id);
    await expect(chatScreen.lineEnv).toHaveClass(/mono/);
    await expect(chatScreen.line).toHaveAttribute('title', `${id} · Example`);

    await controller.rename(id, `${id}-Renamed`);
    await expect(chatScreen.lineEnv).toHaveText(`${id}-Renamed`);
    await expect(chatScreen.lineEnv).not.toHaveClass(/mono/);
    await expect(chatScreen.line).toHaveAttribute('title', `${id}-Renamed · Example`);
  });

  test('the folder screen of an environment with no name is titled by its id in mono', async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: null, status: 'stopped' });
    await controller.holdFolders(id);
    await chatScreen.open();

    await chatScreen.picker.env(id).click();
    await expect(chatScreen.picker.skeleton).toHaveCount(2);
    await expect(chatScreen.picker.title).toHaveText(id);
    await expect(chatScreen.picker.title).toHaveClass(/mono/);
  });
});

test.describe('The folder screen on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test("in the modal's view, its arrow back a level; a folder's pick closes it, starts the environment and its line stands in the head", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id, status: 'stopped' });
    await controller.setFolders(id, ['Example', 'ExampleSpecs']);
    await chatScreen.open();
    const modal = chatScreen.modal;
    const asked = starts(page);

    await chatScreen.list.newChat.click();
    await modal.env(id).click();
    await expect(modal.folderRows).toHaveText(['Example', 'ExampleSpecs']);
    await expect(modal.back).toHaveAttribute('aria-label', 'Back to the environments');
    await modal.back.click();
    await expect(modal.root).toBeVisible();
    await expect(modal.title).toHaveText('Environment');
    expect(asked).toEqual([]);

    await modal.env(id).click();
    expect(await startAnswered(page, id, () => modal.folder('/work/ExampleSpecs').click())).toMatchObject({ env_id: id });
    expect(asked).toEqual([id]);
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.picker.root).toHaveCount(0);

    // Inside the view's head, under "New chat".
    await expect(chatScreen.head.getByTestId('chats.line.folder')).toHaveText('ExampleSpecs');
    expect((await box(chatScreen.line)).y).toBeGreaterThanOrEqual((await box(chatScreen.title)).y + (await box(chatScreen.title)).height);
  });
});
