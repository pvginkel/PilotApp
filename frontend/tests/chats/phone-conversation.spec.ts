/**
 * A conversation on a phone (F178.3, F175.3, F180.5, F176.12), against chats made through Chat's own
 * routes, their replies played on the fake: a chat's view, its head the arrow back, the status mark
 * and the title on one line, and under them, inside the head and lined up with the title, the
 * environment and the folder, or Pilot, the head growing to its two lines; a new chat's head with no
 * mark. A chat whose environment is gone has its bar over the composer at the view's foot, its button
 * opening the picker as a view of its own over the chat's, an entry Back takes off, the chat under it
 * out of sight and keeping its scroll; a pick closes the view and binds the chat; a reload of the
 * view keeps it.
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
  test("its head holds the arrow back, the status mark and the title on one line, and under them, inside the head and lined up with the title, the environment and the folder, the head growing to its two lines; a Pilot chat's line Pilot's; a new chat's head no mark", { tag: '@core' }, async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    const env = await environment(controller, `example/${stem()}`);
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Which trail do we take?'));
    await reply(controller, env, session, 'The north one.');
    const pilot = await standaloneChats.pilot(makeUnique('What is open?'));
    await reply(controller, chats.store, pilot.session, 'Nothing.');
    await chatScreen.open();
    await chatScreen.list.row(chat.id).click();
    await expect(chatScreen.title).toHaveText(chat.title);

    // The arrow back, then the mark, then the title, the mark on the title's line and the arrow beside it.
    await expect(chatScreen.mark).toHaveAttribute('title', 'Running');
    await expect(chatScreen.mark.locator('svg')).toHaveClass(/lucide-circle\b/);
    const [back, mark, title] = [await box(chatScreen.back), await box(chatScreen.mark), await box(chatScreen.title)];
    expect(back.x + back.width).toBeLessThanOrEqual(mark.x);
    expect(mark.x + mark.width).toBeLessThanOrEqual(title.x);
    expect(mark.y + mark.height / 2).toBeCloseTo(title.y + title.height / 2, 0);
    expect(back.y).toBeLessThan(title.y + title.height / 2);
    expect(back.y + back.height).toBeGreaterThan(title.y + title.height / 2);

    // Under them, inside the head, the environment and the folder lined up with the title.
    await expect(chatScreen.lineEnv).toHaveText(`${env}-name`);
    await expect(chatScreen.lineFolder).toHaveText('Camp');
    const [where, head] = [await box(chatScreen.line.locator('.env-where')), await box(chatScreen.head)];
    expect(where.x).toBeCloseTo(title.x, 0);
    expect(where.y).toBeGreaterThanOrEqual(title.y + title.height);
    expect(where.y + where.height).toBeLessThanOrEqual(head.y + head.height);
    // The head grows past its one line's height to hold the two.
    expect(head.height).toBeGreaterThan(52);
    expect(head.y + head.height).toBeLessThanOrEqual((await box(chatScreen.chat.root)).y);

    // The mark follows the chat: stopped, a square's outline.
    await standaloneChats.close(chat.id);
    await expect(chatScreen.mark).toHaveAttribute('title', 'Stopped');
    await expect(chatScreen.mark.locator('svg')).toHaveClass(/lucide-square\b/);

    // A Pilot chat's line: Pilot's, lined up with the title.
    await chatScreen.back.click();
    await chatScreen.list.row(pilot.chat.id).click();
    await expect(chatScreen.title).toHaveText(pilot.chat.title);
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await expect(chatScreen.mark).toBeVisible();
    expect((await box(chatScreen.line.locator('.env-where'))).x).toBeCloseTo((await box(chatScreen.title)).x, 0);

    // A new chat's head: no mark, the pick's line lined up with "New chat".
    await chatScreen.back.click();
    await chatScreen.list.newChat.click();
    await chatScreen.modal.pilot.click();
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await expect(chatScreen.mark).toHaveCount(0);
    const fresh = await box(chatScreen.title);
    expect(fresh.x).toBeCloseTo((await box(chatScreen.back)).x + (await box(chatScreen.back)).width + 6, 0);
    expect((await box(chatScreen.line.locator('.env-where'))).x).toBeCloseTo(fresh.x, 0);
  });

  test("a chat whose environment is gone has its bar over the composer at the view's foot; its button opens the picker as a view of its own, an entry over the chat's that Back and its arrow take off, the chat under it out of sight keeping its scroll; a pick closes it and binds the chat", async ({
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
    await controller.removeEnvironment(ran);
    await expect(chatScreen.goneLine).toHaveText(`${ran}-name, this chat's environment, is gone.`);
    await expect(chatScreen.mark).toHaveAttribute('title', 'Stopped');

    // The bar over the composer, at the view's foot.
    const [bar, frame, screen] = [await box(chatScreen.gone), await box(view.box), await box(chatScreen.root)];
    expect(bar.y + bar.height).toBeLessThanOrEqual(frame.y);
    expect(frame.y - (bar.y + bar.height)).toBeLessThan(16);
    expect(screen.y + screen.height - (frame.y + frame.height)).toBeLessThan(24);
    await expect(view.box).toHaveClass(/\boff\b/);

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
    expect(await box(picker.root)).toEqual(screen);
    await expect(picker.root).toHaveCSS('box-shadow', 'none');
    await expect(picker.back).toBeVisible();
    await expect(picker.close).toHaveCount(0);
    await expect(picker.title).toHaveText('Environment');
    expect(await picker.ids()).toEqual([stopped]);
    await expect(picker.pilot).toHaveCount(0);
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

  test("a reload of the gone environment's picker view finds it standing over the chat, while the chat is read again", async ({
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
