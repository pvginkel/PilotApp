/**
 * Rename in the Environments popup (F177.7, F177.11, F177.12), on a new chat's page: the menu's
 * Rename, in every state but deleting, puts the name's field in its row, filled with the current
 * name and selected, KubeCoder's prompt under it; Enter or leaving the field renames, the value as
 * typed, Esc does not; the rules are the controller's, and a refusal is a toast; a Rename of an
 * environment the fleet no longer holds, or one deleting now, toasts and sends nothing; the
 * picker, the popup and the bare page's pick line take the new name.
 *
 * The worker's fleet holds what its earlier specs left there, so a spec names its environments
 * uniquely.
 */

import type { Page, Request } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';

const PROMPT = 'The name this environment is shown under. Leave it empty to clear the name and fall back to the env-id.';

/** A unique id for a spec's environment, lower-case. */
const envId = () => makeUnique('env').toLowerCase();

/** Adds a running environment of yours named `name`; returns its id. */
async function add(controller: Controller, name: string | null = null) {
  const id = envId();
  await controller.addEnvironment(id, 'example/Example', { name: name ?? id, status: 'running', managedBy: null });
  return id;
}

/** The renames the page sends on the environment from now on, each its body's name. */
function renames(page: Page, id: string): string[] {
  const sent: string[] = [];
  page.on('request', (request: Request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === `/api/environments/${id}/rename`) {
      sent.push((request.postDataJSON() as { name: string }).name);
    }
  });
  return sent;
}

/** Rename's form event on the environment, `success` or `error`. */
const formEvent = (page: Page, id: string, phase: 'success' | 'error') =>
  waitTestEvent<{ formId: string; phase: string; fields?: { env?: string } }>(
    page,
    'form',
    (event) => event.formId === 'envs.rename' && event.phase === phase && event.fields?.env === id,
  );

test.describe("The popup's Rename", () => {
  test("the menu's Rename puts the name's field in the row, filled and selected, KubeCoder's prompt under it; Enter renames, the focus on the row's ⋯", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const name = makeUnique('Named');
    const id = await add(controller, name);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const sent = renames(page, id);

    await popup.env(id).hover();
    await popup.more(id).click();
    expect(await popup.menuVerbs()).toEqual(['restart', 'delete', 'rename']);
    await expect(popup.menuItem('rename')).toHaveText('Rename');
    await popup.menuItem('rename').click();
    await expect(popup.menu).toHaveCount(0);

    const field = popup.renameField(id);
    await expect(field).toBeFocused();
    await expect(field).toHaveValue(name);
    await expect(field).toHaveAccessibleName(`Rename ${name}`);
    expect(await field.evaluate((input: HTMLInputElement) => [input.selectionStart, input.selectionEnd])).toEqual([0, name.length]);
    await expect(popup.renamePrompt(id)).toHaveText(PROMPT);
    await expect(popup.env(id)).toHaveClass(/\brenaming\b/);
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.name')).toHaveCount(0);
    await expect(popup.acts(id)).toHaveCount(0);

    const renamed = `${name}-2`;
    await field.fill(renamed);
    const done = formEvent(page, id, 'success');
    await field.press('Enter');
    await done;
    expect(sent).toEqual([renamed]);
    await expect(field).toHaveCount(0);
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.name')).toHaveText(renamed);
    await expect(popup.more(id)).toBeFocused();
  });

  test('Esc does not rename, the focus on the ⋯; leaving the field renames; the value goes as typed', async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    const name = makeUnique('Named');
    const id = await add(controller, name);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const sent = renames(page, id);
    const field = popup.renameField(id);

    await popup.env(id).hover();
    await popup.more(id).click();
    await popup.menuItem('rename').click();
    await field.fill('Not this one');
    await page.keyboard.press('Escape');
    await expect(field).toHaveCount(0);
    await expect(popup.root).toBeVisible();
    await expect(popup.more(id)).toBeFocused();
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.name')).toHaveText(name);

    await page.keyboard.press('ContextMenu');
    await popup.menuItem('rename').click();
    const typed = `  ${name}-left  `;
    await field.fill(typed);
    const done = formEvent(page, id, 'success');
    await popup.title.click();
    await done;
    expect(sent).toEqual([typed]);
    await expect(field).toHaveCount(0);
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.name')).toHaveText(`${name}-left`);
  });

  test('an empty name clears it, the id shown again in mono; a stopping row has its menu, Rename alone', async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    const id = await add(controller, makeUnique('Named'));
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const name = popup.env(id).getByTestId('chats.envs.popup.env.name');

    await popup.env(id).hover();
    await popup.more(id).click();
    await popup.menuItem('rename').click();
    await popup.renameField(id).fill('');
    const done = formEvent(page, id, 'success');
    await popup.renameField(id).press('Enter');
    await done;
    await expect(name).toHaveText(id);
    await expect(name).toHaveClass(/\bmono\b/);

    // Its field is empty where it has no name.
    await popup.more(id).click();
    await popup.menuItem('rename').click();
    await expect(popup.renameField(id)).toHaveValue('');
    await page.keyboard.press('Escape');

    await controller.setStatus(id, 'stopping');
    await expect(popup.env(id).locator('[data-icon]')).toHaveAttribute('data-icon', 'stop-circle');
    await popup.env(id).hover();
    await popup.more(id).click();
    expect(await popup.menuVerbs()).toEqual(['rename']);
    await popup.menuItem('rename').click();
    await expect(popup.renameField(id)).toBeFocused();
    await page.keyboard.press('Escape');
    await controller.setStatus(id, 'running');
  });

  test('a refusal is a toast in KubeCoder\'s words: "Could not rename <name> — display name is already in use by another environment"', async ({
    people,
    controller,
    chatScreen,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const taken = makeUnique('Taken');
    await add(controller, taken);
    const name = makeUnique('Named');
    const id = await add(controller, name);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;

    await popup.env(id).hover();
    await popup.more(id).click();
    await popup.menuItem('rename').click();
    await popup.renameField(id).fill(taken.toUpperCase());
    const refused = formEvent(page, id, 'error');
    await popup.renameField(id).press('Enter');
    await refused;
    await toastHelper.waitForToastWithText(`Could not rename ${name} — display name is already in use by another environment`);
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.name')).toHaveText(name);
  });

  test('the picker, the popup and the pick line take the new name', async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    const name = makeUnique('Named');
    const id = await add(controller, name);
    await chatScreen.open();
    await chatScreen.picker.env(id).click();
    await expect(chatScreen.lineEnv).toHaveText(name);

    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await popup.env(id).hover();
    await popup.more(id).click();
    await popup.menuItem('rename').click();
    const renamed = `${name}-2`;
    await popup.renameField(id).fill(renamed);
    await popup.renameField(id).press('Enter');
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.name')).toHaveText(renamed);
    await expect(chatScreen.lineEnv).toHaveText(renamed);

    await page.keyboard.press('Escape');
    await expect(popup.root).toHaveCount(0);
    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.env(id)).toHaveText(renamed);
  });

  test('a Rename of an environment the fleet no longer holds, or one deleting now, toasts and sends nothing', async ({
    people,
    controller,
    chatScreen,
    deploymentSse,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const deleting = await add(controller);
    const gone = await add(controller);
    await page.clock.install();
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const [sentDeleting, sentGone] = [renames(page, deleting), renames(page, gone)];
    const changed = (match: (data: { environments: { env_id: string; status: string }[]; left: string[] }) => boolean) =>
      waitForSseEvent(page, { streamId: 'fleet_changed', phase: 'message', matcher: (event) => match(event.data as never) });

    // The page's timers stand still: the fleet the browser holds moves on before its rows are drawn again.
    await popup.env(deleting).hover();
    await popup.more(deleting).click();
    await popup.menuItem('rename').click();
    await popup.renameField(deleting).fill('Never sent');
    // eslint-disable-next-line no-restricted-properties -- The page's own clock, read to pause it.
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
    const nowDeleting = changed(({ environments }) => environments.some((environment) => environment.env_id === deleting && environment.status === 'deleting'));
    await controller.setStatus(deleting, 'deleting');
    await nowDeleting;
    await popup.renameField(deleting).press('Enter');
    await toastHelper.expectErrorToast(`${deleting} is deleting now — Rename is no longer offered on it.`);
    await page.clock.resume();

    await popup.env(gone).hover();
    await popup.more(gone).click();
    await expect(popup.menuItem('rename')).toBeVisible();
    // eslint-disable-next-line no-restricted-properties -- The page's own clock, read to pause it.
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
    const left = changed((data) => data.left.includes(gone));
    await controller.removeEnvironment(gone);
    await left;
    await popup.menuItem('rename').dispatchEvent('click');
    await toastHelper.expectErrorToast(`${gone} is no longer in the fleet.`);
    await page.clock.resume();
    await expect(popup.env(gone)).toHaveCount(0);
    await expect(popup.renameField(gone)).toHaveCount(0);
    expect([...sentDeleting, ...sentGone]).toEqual([]);
    await controller.removeEnvironment(deleting);
  });
});
