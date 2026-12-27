/**
 * Reading and writing in a chat of Chat's off a phone (F178.5, F178.6), against chats made through
 * Chat's own routes, their replies played on the fake. Send puts the message at the column's end at
 * once, its record taking its place; while the party answers Stop stands in Send's place and ends the
 * answer; a stopped chat takes a message, which resumes it. What the composer shows, its keys and its
 * focus are src/components/chats/chat-composer.browser.test.tsx's, the words not sent, kept by the
 * chat, src/components/chat/composer.browser.test.tsx's, and a message the server refuses
 * new-chat.spec.ts's. Seen at its end: a reply's dot on its row while its chat is not shown at its
 * end, gone once it is, here and at once on the person's other device; a reply watched as it lands
 * leaving none, and one below where the reader scrolled its dot until they are back at the end. A mark
 * that fails is src/components/chats/chat-seen.browser.test.tsx's, and the open chat's row kept in view
 * where a message moves it src/components/chats/chat-list-moved.browser.test.tsx's.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec names its
 * chats uniquely and reads the rows it made, which stand first, being the newest.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { ChatScreenPage } from '../support/page-objects/chat-screen-page';
import type { Controller } from '../support/controller';
import { LONG, text } from '../chat/chat-tab/support';

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

/** The session of the environment's that works on a turn, once one does: a resume's, its name freed by the close. */
async function working(controller: Controller, envId: string): Promise<string> {
  let session = '';
  await expect
    .poll(async () => {
      session = (await controller.sessionViews(envId)).find((each) => each.working)?.name ?? '';
      return session;
    })
    .not.toBe('');
  return session;
}

test.describe("Writing in a chat of Chat's", () => {
  test("Send's message stands at the column's end from the press, its record then in its place; Stop in Send's place ends the answer, what was typed meanwhile kept; a stopped chat takes a message, which resumes it", { tag: '@cache' }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn({ name: 'Ada Example' });
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Which tent?'));
    await controller.finish(env, session, 'success', 'The dome.');
    await chatScreen.open();
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    const view = chatScreen.chat;
    await expect(view.replyEnds).toHaveCount(1);

    // Send: the message at the column's end from the press, out of the field, its record in its place, shown once.
    await view.field.fill('And the pegs?');
    const shown = await view.watchMessages();
    const sent = view.acted('send');
    await view.field.press('Control+Enter');
    await view.expectWords('');
    await sent;
    await expect(view.standIns).toHaveCount(0);
    await expect(view.messageTexts).toHaveText([chat.title, 'And the pegs?']);
    await expect.poll(shown).toEqual([
      [1, 0],
      [2, 1],
      [2, 0],
    ]);

    // While Claude answers, Stop in Send's place, which ends the answer where it is; what was typed meanwhile stays.
    await expect(view.stop).toHaveAttribute('title', 'Stop Claude’s answer');
    await expect(view.send).toHaveCount(0);
    await view.field.pressSequentially('Only the blue ones.');
    await controller.play(env, session, [text('pegs', 'Twelve pegs.')]);
    await expect(view.texts.last()).toHaveText('Twelve pegs.');
    const stopped = view.acted('stop');
    await view.stop.click();
    await stopped;
    await expect(view.replyEnds.last()).toContainText('· Stopped');
    await expect(view.stop).toHaveCount(0);
    await expect(view.send).toBeEnabled();
    await view.expectWords('Only the blue ones.');

    // Stopped, the chat takes a message: it stands after the Stopped divider, and its record under it resumes the chat.
    await standaloneChats.close(chat.id);
    await expect(view.closed).toHaveCount(1);
    await expect(chatScreen.list.part(chat.id, 'mark')).toHaveAttribute('title', 'Stopped');
    const resumes = await view.watchMessages();
    await view.send.click();
    await view.expectWords('');
    const resumed = await working(controller, env);
    await expect(view.messageTexts.last()).toHaveText('Only the blue ones.');
    await expect(view.root.getByTestId('chat.resumed')).toHaveCount(1);
    await expect(view.standIns).toHaveCount(0);
    await expect.poll(resumes).toEqual([
      [2, 0],
      [3, 1],
      [3, 0],
    ]);
    await expect(chatScreen.list.part(chat.id, 'mark')).toHaveAttribute('title', 'Running');
    await expect(view.stop).toBeVisible();
    await controller.finish(env, resumed, 'success', 'Blue ones it is.');
    await expect(view.replyEnds).toHaveCount(3);
    await expect(view.stop).toHaveCount(0);
  });
});

test.describe("Reading a chat of Chat's", () => {
  test("a reply puts the dot on its row while its chat is not shown at its end; shown there, the chat is seen, its dot gone here and at once on the person's other device; a reply watched as it lands leaves none, one that ends below where the reader scrolled its dot until they are back at the end", { tag: '@live' }, async ({
    page,
    people,
    controller,
    chatScreen,
    standaloneChats,
    deploymentSse,
  }) => {
    await people.signIn();
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Which tent?'));
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    const list = chatScreen.list;
    await expect(list.row(chat.id)).toBeVisible();
    await expect(list.part(chat.id, 'unread')).toHaveCount(0);

    // The person's other device, on Chat's screen too.
    const device = await page.context().newPage();
    const elsewhere = new ChatScreenPage(device);
    await elsewhere.open();
    await expect(elsewhere.list.row(chat.id)).toBeVisible();

    // A reply that ends while the chat is not open: the dot on its row, here and there.
    await controller.play(env, session, [text('dome', 'The dome.')]);
    await controller.finish(env, session, 'success', 'The dome.');
    await expect(list.part(chat.id, 'unread')).toBeVisible();
    await expect(elsewhere.list.part(chat.id, 'unread')).toBeVisible();
    expect((await standaloneChats.get(chat.id)).unread).toBe(true);

    // Opened, it shows at its end: seen, its dot gone here and, with no read of its own, there.
    const view = chatScreen.chat;
    const marked = view.acted('read');
    await list.row(chat.id).click();
    await marked;
    await expect(view.texts).toHaveText(['The dome.']);
    await expect(list.part(chat.id, 'unread')).toHaveCount(0);
    await expect(elsewhere.list.part(chat.id, 'unread')).toHaveCount(0);
    expect((await standaloneChats.get(chat.id)).unread).toBe(false);

    // A reply watched as it lands: seen, and its row never shows the dot.
    await standaloneChats.send(chat.id, 'And the pegs?');
    await expect(view.stop).toBeVisible();
    await page.evaluate(() => {
      const found = { dot: false };
      (window as unknown as { dotFound: typeof found }).dotFound = found;
      const look = () => {
        if (document.querySelector('[data-testid="chats.list.row.unread"]') !== null) found.dot = true;
      };
      new MutationObserver(look).observe(document.body, { subtree: true, childList: true });
    });
    const watched = view.acted('read');
    await controller.play(env, session, [text('pegs', 'Twelve.')]);
    await controller.finish(env, session, 'success', 'Twelve.');
    await watched;
    await expect(view.texts.last()).toHaveText('Twelve.');
    expect((await standaloneChats.get(chat.id)).unread).toBe(false);
    expect(await page.evaluate(() => (window as unknown as { dotFound: { dot: boolean } }).dotFound.dot)).toBe(false);

    // One that ends below where the reader scrolled leaves its dot until they are back at the chat's end.
    await standaloneChats.send(chat.id, 'And the route?');
    await expect(view.stop).toBeVisible();
    await controller.play(env, session, [text('route', LONG)]);
    await expect(view.texts).toHaveCount(3);
    const up = view.sticky(false);
    await view.body.hover();
    await page.mouse.wheel(0, -600);
    await up;
    await controller.finish(env, session, 'success', 'The route.');
    await expect(list.part(chat.id, 'unread')).toBeVisible();
    await page.mouse.wheel(0, 100_000);
    await expect(list.part(chat.id, 'unread')).toHaveCount(0);
    await device.close();
  });
});
