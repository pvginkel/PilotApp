/**
 * A chat whose environment is gone on a phone, on the real stack (F180.5, F176.12): the status mark in
 * its head follows it live as KubeCoder deletes the environment; the button of the bar over its
 * composer opens the picker as a view of its own over the chat's, an entry Back takes off, the chat
 * under it out of sight and keeping its scroll; a pick closes the view and binds the chat; a reload of
 * the view keeps it. The bar and the picker themselves are
 * src/components/chats/gone-environment.browser.test.tsx's, and the head of a conversation's view
 * src/components/chats/chat-screen-head.browser.test.tsx's.
 *
 * The worker's backend holds every chat its earlier specs made, and its fleet their environments, so
 * a spec names its environments and their repositories uniquely.
 */

import type { Locator, Page } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { text } from '../chat/chat-tab/support';

const PHONE = { width: 390, height: 844 };

/** A reply long enough to scroll a phone's column. */
const LONG = ['The route, stage by stage:', '', ...Array.from({ length: 60 }, (_, index) => `${index + 1}. Stage ${index + 1}, by the lake.`)].join('\n');

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The hash of the page's address. */
const hashOf = (page: Page) => page.evaluate(() => window.location.hash);

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

/** An environment of the repository's named `<id>-name`, running unless `status` says otherwise; its id. */
async function environment(controller: Controller, repo: string, status: 'running' | 'stopped' = 'running'): Promise<string> {
  const id = stem();
  await controller.addEnvironment(id, repo, { name: `${id}-name`, status });
  return id;
}

/** The party's reply in the session's turn: its words, then the turn's end. */
async function reply(controller: Controller, envId: string, session: string, words: string): Promise<void> {
  await controller.play(envId, session, [text(makeUnique('reply'), words)]);
  await controller.finish(envId, session, 'success', words);
}

test.use({ viewport: PHONE, hasTouch: true });

test.describe("A conversation's view on a phone", () => {
  test("the bar's button on a chat whose environment is gone opens the picker as a view of its own, an entry over the chat's that Back and its arrow take off, the chat under it out of sight keeping its scroll; a pick closes it and binds the chat", { tag: ['@core', '@flow'] }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn();
    const repo = `example/${stem()}`;
    const ran = await environment(controller, repo);
    const stopped = await environment(controller, repo, 'stopped');
    const { chat, session } = await standaloneChats.inEnvironment(ran, '/work/Camp', makeUnique('Plan the route.'));
    await reply(controller, ran, session, LONG);
    await chatScreen.open();
    const view = chatScreen.chat;
    const picker = chatScreen.gonePicker;
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    await expect(chatScreen.mark).toHaveAttribute('title', 'Running');
    await controller.removeEnvironment(ran);
    await expect(chatScreen.goneLine).toHaveText(`${ran}-name, this chat's environment, is gone.`);
    await expect(chatScreen.mark).toHaveAttribute('title', 'Stopped');

    // The chat scrolled up from its end.
    const up = view.sticky(false);
    await view.body.hover();
    await page.mouse.wheel(0, -400);
    await up;
    const scrolled = await view.body.evaluate((body) => body.scrollTop);
    expect(scrolled).toBeGreaterThan(0);

    // Its button: the picker as a view of its own across the screen, an entry over the chat's; the chat under it out of sight.
    const length = await historyLength(page);
    await chatScreen.gonePick.click();
    await expect(picker.root).toBeVisible();
    expect(await historyLength(page)).toBe(length + 1);
    expect(await hashOf(page)).toBe(`#chat/${chat.id}`);
    expect(await box(picker.root)).toEqual(await box(chatScreen.root));
    await expect(chatScreen.head).toBeHidden();
    await expect(view.root).toBeHidden();
    await expect(chatScreen.list.root).toBeHidden();

    // Back takes it off: the chat as it was, its scroll kept; Forward shows it again.
    await page.goBack();
    await expect(picker.root).toHaveCount(0);
    await expect(view.root).toBeVisible();
    await expect(chatScreen.head).toBeVisible();
    expect(await view.body.evaluate((body) => body.scrollTop)).toBe(scrolled);
    await expect(chatScreen.gonePick).toHaveAttribute('aria-expanded', 'false');
    await page.goForward();
    await expect(picker.root).toBeVisible();

    // Its arrow takes it off too.
    await picker.back.click();
    await expect(picker.root).toHaveCount(0);
    await expect(view.root).toBeVisible();
    expect(await view.body.evaluate((body) => body.scrollTop)).toBe(scrolled);

    // A pick closes it, its entry taken off, and binds the chat: the bar gone, the composer enabled with the focus.
    await chatScreen.gonePick.click();
    const bound = view.acted('bind');
    await picker.env(stopped).click();
    await expect(picker.root).toHaveCount(0);
    await bound;
    await expect(chatScreen.gone).toHaveCount(0);
    await expect(view.box).not.toHaveClass(/\boff\b/);
    await expect(view.field).toBeFocused();
    await expect(chatScreen.lineEnv).toHaveText(`${stopped}-name`);
    expect(await hashOf(page)).toBe(`#chat/${chat.id}`);
    await page.goBack();
    await expect(chatScreen.list.root).toBeVisible();
  });

  test("a reload of the gone environment's picker view finds it standing over the chat, while the chat is read again", { tag: '@persist' }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn();
    const repo = `example/${stem()}`;
    const ran = await environment(controller, repo);
    const stopped = await environment(controller, repo, 'stopped');
    const { chat, session } = await standaloneChats.inEnvironment(ran, '/work/Camp', makeUnique('Plan the route.'));
    await reply(controller, ran, session, 'By the lake.');
    await controller.removeEnvironment(ran);
    await chatScreen.open();
    await chatScreen.list.row(chat.id).click();
    await chatScreen.gonePick.click();
    const picker = chatScreen.gonePicker;
    await expect(picker.root).toBeVisible();

    await page.reload();
    await expect(picker.root).toBeVisible();
    expect(await picker.ids()).toEqual([stopped]);
    await expect(chatScreen.chat.root).toBeHidden();

    // Its entry still the picker's: Back takes it off, the chat under it.
    await page.goBack();
    await expect(picker.root).toHaveCount(0);
    await expect(chatScreen.chat.root).toBeVisible();
    await expect(chatScreen.gone).toBeVisible();
  });
});
