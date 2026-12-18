/**
 * The environment picker's folder screen, the start on the pick and what a pick yields (F176.6 to
 * F176.9, F176.11, F176.14, F179.2): every pick of an
 * environment on New chat's picker is Pilot's start for a person, a running one's as a stopped
 * one's, which stamps its use (POST /api/environments/<env_id>/start; the backend suite pins the
 * stamp). The folder screen opens at once, two skeleton rows, production's Skeleton pulsing under
 * reduced motion too, standing for the start and the folder read; then the folders by the cwd rule,
 * or the pick taken at once where the read gives one. A start or a read that fails is one line,
 * "Failed: <reason>", with no Retry; one stopped meanwhile takes the screen back to the list; the
 * start goes on when the screen is left, and a stream that comes up again while the screen waits on
 * its end asks again. A pick yields the environment and the folder, which the bare page puts under
 * "New chat" in their one form, the name following the fleet; or Pilot.
 *
 * The worker's fleet holds what its earlier specs left there, so a spec names its environments
 * uniquely.
 */

import type { Locator, Page } from '@playwright/test';
import { cssColour } from '../support/contrast';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitForUiState } from '../support/helpers';

const PHONE = { width: 390, height: 844 };

/** A unique id for a spec's environment, lower-case. */
const envId = () => makeUnique('env').toLowerCase();

/** The answer to the pick's start of the environment. */
async function startAnswered(page: Page, id: string, pick: () => Promise<void>): Promise<{ env_id: string; state: string }> {
  const answer = page.waitForResponse(
    (response) => response.request().method() === 'POST' && new URL(response.url()).pathname === `/api/environments/${id}/start`,
  );
  await pick();
  return (await (await answer).json()) as { env_id: string; state: string };
}

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

/** The element's opacity as the page draws it now, an animation's frame included. */
const opacity = (locator: Locator) => locator.evaluate((element) => getComputedStyle(element).opacity);

test.describe('The folder screen', () => {
  test("a running environment's pick is Pilot's start for a person, then its folders by the cwd rule, a press picking one", async ({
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

    expect(await startAnswered(page, id, () => picker.env(id).click())).toMatchObject({ env_id: id, state: 'running' });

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

    // A press picks the environment with the folder: the page form gone, the pick under "New chat".
    await picker.folder('/work/Example/bot').click();
    await expect(picker.root).toHaveCount(0);
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.lineEnv).toHaveText(`${id}-Named`);
    await expect(chatScreen.lineFolder).toHaveText('Example/bot');
    await expect(chatScreen.line).toHaveAttribute('title', `${id}-Named · Example/bot`);
    await expect(chatScreen.line).not.toContainText('·');
  });

  test('a read that gives one folder takes the pick at once, the screen not staying', async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Solo', { name: id });
    await chatScreen.open();

    const landed = waitForUiState(page, 'env-picker.folders', 'ready');
    await chatScreen.picker.env(id).click();
    expect((await landed).metadata).toEqual({ env_id: id, outcome: 'picked' });
    await expect(chatScreen.picker.root).toHaveCount(0);
    await expect(chatScreen.lineEnv).toHaveText(id);
    await expect(chatScreen.lineFolder).toHaveText('Solo');
  });

  test("a stopped environment's pick starts it: two skeleton rows at once, pulsing under reduced motion, then its folders", async ({
    people,
    controller,
    chatScreen,
    page,
    deploymentSse,
  }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id, status: 'stopped' });
    await controller.settleStarts(id, null);
    await controller.setFolders(id, ['Example', 'ExampleSpecs']);
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();
    const picker = chatScreen.picker;

    expect(await startAnswered(page, id, () => picker.env(id).click())).toMatchObject({ env_id: id, state: 'accepted' });

    // Production's Skeleton, still pulsing: each row's icon and bar fade in and out; no words of the start.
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

    // Once it runs, its folders.
    await controller.setStatus(id, 'running');
    await expect(picker.folderRows).toHaveText(['Example', 'ExampleSpecs']);
    await expect(picker.skeleton).toHaveCount(0);
    await expect(picker.folderList).toHaveAttribute('aria-busy', 'false');
  });

  test('a start goes on when the screen is left, and a pick of the one starting waits on it', async ({ people, controller, chatScreen, page, deploymentSse }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Waited', { name: id, status: 'stopped' });
    await controller.settleStarts(id, null);
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();
    const modal = chatScreen.modal;

    await chatScreen.list.newChat.click();
    expect(await startAnswered(page, id, () => modal.env(id).click())).toMatchObject({ state: 'accepted' });
    await expect(modal.skeleton).toHaveCount(2);
    await modal.close.click();
    await expect(modal.root).toHaveCount(0);

    // Picked again while it comes up: no start of its own, the one under way waited on.
    await chatScreen.list.newChat.click();
    await expect(modal.env(id).locator('.env-glyph')).not.toHaveClass(/running/);
    expect(await startAnswered(page, id, () => modal.env(id).click())).toMatchObject({ state: 'accepted' });
    await expect(modal.skeleton).toHaveCount(2);
    await controller.setStatus(id, 'running');
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.lineFolder).toHaveText('Waited');
  });

  test("a start that fails says the controller's reason in one line, with no Retry; a pick again starts it again", async ({
    people,
    controller,
    chatScreen,
    page,
    deploymentSse,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Broken', { name: id, status: 'stopped' });
    await controller.settleStarts(id, 'error', { severity: 'error', title: 'The pod cannot start', detail: 'Its image is missing' });
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();
    const picker = chatScreen.picker;

    await picker.env(id).click();
    await expect(picker.failed).toHaveText('Failed: The pod cannot start');
    await expect(picker.failed).toHaveCSS('color', await cssColour(page, 'hsl(var(--destructive-text))'));
    await expect(picker.failed.locator('svg.icon')).toHaveCount(1);
    await expect(picker.skeleton).toHaveCount(0);
    await expect(picker.folders.getByRole('button')).toHaveCount(0);

    // The arrow back to the list, and a pick of it starting it again.
    await picker.back.click();
    await expect(picker.title).toHaveText('Environment');
    await expect(picker.find).toBeFocused();
    await controller.settleStarts(id, 'running');
    await picker.env(id).click();
    await expect(picker.root).toHaveCount(0);
    await expect(chatScreen.lineFolder).toHaveText('Broken');
  });

  test('one stopped meanwhile takes the screen back to the list', async ({ people, controller, chatScreen, page, deploymentSse }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id, status: 'stopped' });
    await controller.settleStarts(id, null);
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();
    const picker = chatScreen.picker;

    expect(await startAnswered(page, id, () => picker.env(id).click())).toMatchObject({ state: 'accepted' });
    await expect(picker.skeleton).toHaveCount(2);
    await controller.setStatus(id, 'stopped');
    await expect(picker.folders).toHaveCount(0);
    await expect(picker.title).toHaveText('Environment');
    await expect(picker.env(id)).toBeVisible();
    await expect(picker.find).toBeFocused();
  });

  test('a stream that comes up again while the screen waits asks again, which answers the end it missed', async ({
    people,
    controller,
    chatScreen,
    outage,
    deploymentSse,
    page,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Missed', { name: id, status: 'stopped' });
    await controller.settleStarts(id, null);
    await chatScreen.open();
    await deploymentSse.ensureConnected();

    expect(await startAnswered(page, id, () => chatScreen.picker.env(id).click())).toMatchObject({ state: 'accepted' });
    await outage.drop();
    await expect.poll(async () => (await deploymentSse.getStatus()).isConnected).toBe(false);
    // Its end told to no stream of the page's.
    await controller.setStatus(id, 'running');
    await expect(chatScreen.picker.skeleton).toHaveCount(2);

    expect(await startAnswered(page, id, () => outage.end())).toMatchObject({ state: 'running' });
    await expect(chatScreen.picker.root).toHaveCount(0);
    await expect(chatScreen.lineFolder).toHaveText('Missed');
  });

  test("a read that fails says the controller's title", async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id });
    await controller.unreachable(id);
    await chatScreen.open();

    await chatScreen.picker.env(id).click();
    await expect(chatScreen.picker.failed).toHaveText(`Failed: the worker of ${id} does not answer`);
    await expect(chatScreen.line).toBeEmpty();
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
    await controller.settleStarts(id, null);
    await chatScreen.open();

    await chatScreen.picker.env(id).click();
    await expect(chatScreen.picker.title).toHaveText(id);
    await expect(chatScreen.picker.title).toHaveClass(/mono/);
  });
});

test.describe('The folder screen on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test("in the modal's view, its arrow back a level; a pick closes it and its line stands in the head", async ({
    people,
    controller,
    chatScreen,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id });
    await controller.setFolders(id, ['Example', 'ExampleSpecs']);
    await chatScreen.open();
    const modal = chatScreen.modal;

    await chatScreen.list.newChat.click();
    await modal.env(id).click();
    await expect(modal.folderRows).toHaveText(['Example', 'ExampleSpecs']);
    await expect(modal.back).toHaveAttribute('aria-label', 'Back to the environments');
    await modal.back.click();
    await expect(modal.root).toBeVisible();
    await expect(modal.title).toHaveText('Environment');

    await modal.env(id).click();
    await modal.folder('/work/ExampleSpecs').click();
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.picker.root).toHaveCount(0);

    // Inside the view's head, under "New chat".
    await expect(chatScreen.head.getByTestId('chats.line.folder')).toHaveText('ExampleSpecs');
    expect((await box(chatScreen.line)).y).toBeGreaterThanOrEqual((await box(chatScreen.title)).y + (await box(chatScreen.title)).height);
  });
});
