/**
 * Rename in the Environments popup on the real stack (F177.11, F177.12), on a new chat's page: the
 * picker, the popup and the bare page's pick line take the new name. The name's field, its keys, what
 * it sends and its refusals are src/components/environments/env-rename.browser.test.tsx's.
 *
 * The worker's fleet holds what its earlier specs left there, so a spec names its environments
 * uniquely.
 */

import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

/** A unique id for a spec's environment, lower-case. */
const envId = () => makeUnique('env').toLowerCase();

/** Adds a running environment of yours named `name`; returns its id. */
async function add(controller: Controller, name: string | null = null) {
  const id = envId();
  await controller.addEnvironment(id, 'example/Example', { name: name ?? id, status: 'running', managedBy: null });
  return id;
}

test.describe("The popup's Rename", () => {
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
});
