/**
 * The Environments popup's lists live (F177.3, F177.12, F177.13), on a new chat's page: the rows
 * and the description's counts as the fleet changes while the popup shows; and on a phone a view over
 * Chat's list in the browser's history (F98.4), which closes with the window's width. The popup over
 * the screen, its head, the ways it closes and a phone's form are chat-screen-popup.browser.test.tsx's
 * in src/components/chats/, a row env-popup.browser.test.tsx's in src/components/environments/, and
 * what each of KubeCoder's two lists holds, their order and a row's tooltip, its hover, env-list,
 * fleet and env-row.test.ts's in src/lib/.
 *
 * The worker's fleet holds what its earlier specs left there, its store running among yours
 * included, so a spec names its environments uniquely and reads the description's counts by their
 * change; the empty default list's line is out of the suite's reach.
 */

import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { EnvPopupPage } from '../support/page-objects/chat-screen-page';

const PHONE = { width: 390, height: 844 };

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

type Status = 'provisioning' | 'starting' | 'running' | 'stopping' | 'stopped' | 'deleting' | 'error';

/** Adds an environment of yours named as its id; returns its id. */
async function add(controller: Controller, id: string, status: Status) {
  await controller.addEnvironment(id, 'example/Example', { name: id, status, managedBy: null });
  return id;
}

/** What the default list's description counts as hidden, a kind it leaves out counting none. */
async function hiddenCounts(popup: EnvPopupPage): Promise<{ stopped: number; managed: number }> {
  const text = (await popup.description.count()) === 0 ? '' : await popup.description.innerText();
  const count = (kind: string) => Number(new RegExp(`(\\d+) ${kind}`).exec(text)?.[1] ?? 0);
  return { stopped: count('stopped'), managed: count('managed') };
}

test.describe("The popup's rows", () => {
  test('the rows follow the fleet while the popup shows: a state, a name, an issue, one created and one deleted', { tag: '@live' }, async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const at = stem();
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const before = await hiddenCounts(popup);

    const id = await add(controller, `${at}-1`, 'running');
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'vm-running');
    await controller.setStatus(id, 'stopping');
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'stop-circle');

    // Stopped cleanly, it leaves the default list for the hidden one; an issue brings it back.
    await controller.setStatus(id, 'stopped');
    await expect(popup.env(id)).toHaveCount(0);
    await expect.poll(() => hiddenCounts(popup)).toEqual({ stopped: before.stopped + 1, managed: before.managed });
    await controller.addIssue(id, { severity: 'warning', title: 'Its worker is outdated' });
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'vm-outline');
    await expect(popup.env(id)).toHaveAttribute('title', /Warning: Its worker is outdated/);

    await controller.rename(id, `${at}-renamed`);
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.name')).toHaveText(`${at}-renamed`);

    await controller.removeEnvironment(id);
    await expect(popup.env(id)).toHaveCount(0);
  });
});

test.describe('The Environments popup on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test("is a view over Chat's list, opened from its head, which Back takes off as its arrow and Esc do; Back from the list is the home", { tag: '@flow' }, async ({
    people,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await chatScreen.open();
    const popup = chatScreen.popup;

    // Back takes it off on the hidden list; it opens on the default list again.
    await chatScreen.list.envs.click();
    await expect(popup.root).toBeVisible();
    await popup.swap.click();
    await expect(popup.description).toHaveText('hidden');
    await page.goBack();
    await expect(popup.root).toHaveCount(0);
    await expect(chatScreen.list.root).toBeVisible();
    await chatScreen.list.envs.click();
    await expect(popup.swap).toHaveAttribute('title', 'Show hidden environments');

    // Its arrow, then Esc.
    await popup.exit.click();
    await expect(popup.root).toHaveCount(0);
    await chatScreen.list.envs.click();
    await page.keyboard.press('Escape');
    await expect(popup.root).toHaveCount(0);

    // Back from the list is the home.
    await expect(chatScreen.list.root).toBeVisible();
    await page.goBack();
    await expect(page.getByTestId('home')).toBeVisible();
  });

  test("closes as the window leaves a phone's width", { tag: '@flow' }, async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();
    const popup = chatScreen.popup;

    await chatScreen.list.envs.click();
    await expect(popup.root).toBeVisible();
    await page.setViewportSize({ width: 1280, height: 720 });
    await expect(popup.root).toHaveCount(0);
    // Its view's entry taken off, `/projects/chat` off a phone a new chat, beside the list.
    await expect(page).toHaveURL('/projects/chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.title).toBeVisible();
    await expect(chatScreen.list.root).toBeVisible();

    // Off a phone it is the page's popup, which its icon pressed again closes, and Chat going out of sight, no press in the page.
    await chatScreen.list.envs.click();
    await expect(popup.root).toBeVisible();
    await expect(chatScreen.list.envs).toHaveAttribute('aria-expanded', 'true');
    await chatScreen.list.envs.click();
    await expect(popup.root).toHaveCount(0);
    await chatScreen.list.envs.click();
    await expect(popup.root).toBeVisible();
    await page.goBack();
    await expect(chatScreen.root).toBeHidden();
    await expect(popup.root).toHaveCount(0);
  });
});
