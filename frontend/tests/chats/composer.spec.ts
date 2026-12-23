/**
 * Reading and writing in a chat of Chat's off a phone (F178.5, F178.6, F178.2), against chats made
 * through Chat's own routes, their replies played on the fake. The composer on a chat that exists:
 * the box, its foot's right the chat's own model and effort, no `…` menu, the field named for the
 * party; Send puts the message at the column's end at once, its record taking its place, the focus
 * staying in the field; while the party answers Stop stands in Send's place in every viewer's
 * composer, whoever sent the message, the field taking typing and Ctrl+Enter sending nothing, and
 * Stop ends the answer, the focus in the field; a stopped chat takes a message, which resumes it;
 * the words not sent kept in the browser by the chat until the server takes them, a send the server
 * refuses putting them back over what was typed since, the refusal toasted in the API's words. Seen
 * at its end: a reply's dot on its row while its chat is not shown at its end, gone once it is,
 * here and at once on the person's other device; a reply watched as it lands leaving none; a reply
 * below where the reader scrolled leaving its dot until they scroll to the end; a mark that fails
 * made again the next time the chat shows at its end. The open chat's row kept in view where a
 * message moves it.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec names its
 * chats uniquely and reads the rows it made, which stand first, being the newest.
 */

import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';
import { ChatScreenPage } from '../support/page-objects/chat-screen-page';
import type { Controller } from '../support/controller';
import { LONG, text } from '../chat/chat-tab/support';
import { setDesktopViewport } from '../support/screen';

const UNSENT_KEY = 'pilot.unsent';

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
  test("its composer: the chat's own model and effort and no menu; Send puts the message at the column's end at once, the focus in the field; Stop in Send's place for the whole answer in every viewer's composer, whoever sent the message, the field taking typing and Ctrl+Enter sending nothing; Stop ends the answer; a stopped chat takes a message, which resumes it", async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn({ name: 'Ada Example' });
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    const bea = await chats.other('Bea Example', makeUnique('bea', 8));
    const runsOn = { model: 'sonnet', reasoning_effort: 'high' } as const;
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Which tent?'), undefined, runsOn);
    await controller.finish(env, session, 'success', 'The dome.');
    await chatScreen.open();
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    const view = chatScreen.chat;
    await expect(view.replyEnds).toHaveCount(1);

    // The box: the hint over the empty field, named for Claude; the chat's own model and effort, then Send, and no menu.
    await expect(view.hint).toHaveText('At your service');
    await expect(view.field).toHaveAccessibleName('Message Claude');
    await expect(view.runsOn).toHaveText('Sonnet · High');
    await expect(view.foot.locator('button')).toHaveCount(1);
    await expect(view.send).toBeDisabled();

    // Send: the message at the column's end from the press, out of the field, its record in its place, shown once.
    await view.field.fill('And the pegs?');
    const shown = await view.watchMessages();
    const sent = view.acted('send');
    const restore = await slowNetwork(page, 1_500);
    await view.field.press('Control+Enter');
    await expect(view.standInTexts).toHaveText(['And the pegs?']);
    await expect(view.messageTexts).toHaveText([chat.title, 'And the pegs?']);
    await view.expectWords('');
    await expect(view.field).toBeFocused();
    await expect(view.send).toBeDisabled();
    await restore();
    await sent;
    await expect(view.standIns).toHaveCount(0);
    await expect(view.messageTexts).toHaveText([chat.title, 'And the pegs?']);
    await expect.poll(shown).toEqual([
      [1, 0],
      [2, 1],
      [2, 0],
    ]);

    // While Claude answers, Stop in Send's place; the field takes typing, and Ctrl+Enter sends nothing.
    await expect(view.stop).toBeVisible();
    await expect(view.stop).toHaveAttribute('title', 'Stop Claude’s answer');
    await expect(view.send).toHaveCount(0);
    await view.field.pressSequentially('Only the blue ones.');
    await view.field.press('Control+Enter');
    await view.expectWords('Only the blue ones.');
    await expect(view.messages).toHaveCount(2);

    // Stop ends the answer where it is, the focus in the field.
    await controller.play(env, session, [text('pegs', 'Twelve pegs.')]);
    await expect(view.texts.last()).toHaveText('Twelve pegs.');
    await view.texts.last().selectText();
    const stopped = view.acted('stop');
    await view.stop.click();
    await stopped;
    await expect(view.field).toBeFocused();
    await expect(view.replyEnds.last()).toContainText('· Stopped');
    await expect(view.stop).toHaveCount(0);
    await expect(view.send).toBeEnabled();

    // Another person's message: Stop in this viewer's composer too, for the whole answer.
    await bea.sendChat(chat.id, 'And the mallet?');
    await expect(view.stop).toBeVisible();
    await expect(view.messageTexts.last()).toHaveText('And the mallet?');
    await expect(view.names.last()).toHaveText('Bea Example');
    await working(controller, env);
    await controller.play(env, session, [text('mallet', 'The rubber one.')]);
    await expect(view.texts.last()).toHaveText('The rubber one.');
    await expect(view.stop).toBeVisible();
    await controller.finish(env, session, 'success', 'The rubber one.');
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
    await expect(view.field).toBeFocused();
    const resumed = await working(controller, env);
    await expect(view.messageTexts.last()).toHaveText('Only the blue ones.');
    await expect(view.root.getByTestId('chat.resumed')).toHaveCount(1);
    await expect(view.standIns).toHaveCount(0);
    await expect.poll(resumes).toEqual([
      [3, 0],
      [4, 1],
      [4, 0],
    ]);
    await expect(chatScreen.list.part(chat.id, 'mark')).toHaveAttribute('title', 'Running');
    await controller.finish(env, resumed, 'success', 'Blue ones it is.');
    await expect(view.replyEnds).toHaveCount(4);
  });

  test("keeps the words not sent in the browser by the chat, after a reload too, until the server takes them; a send the server refuses puts its words back over what was typed since, the refusal toasted in the API's words", async ({
    page,
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
    storeUpdate,
    toastHelper,
    backendUrl,
  }) => {
    await people.signIn();
    const one = await standaloneChats.pilot(makeUnique('Which stove?'));
    await controller.finish(chats.store, one.session, 'success', 'The gas one.');
    const two = await standaloneChats.pilot(makeUnique('Which pan?'));
    await controller.finish(chats.store, two.session, 'success', 'The steel one.');
    const kept = () => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, string>, UNSENT_KEY);
    await chatScreen.open();
    const list = chatScreen.list;
    const view = chatScreen.chat;
    await list.row(one.chat.id).click();
    await expect(view.replyEnds).toHaveCount(1);
    await expect(view.field).toHaveAccessibleName('Message Pilot');

    // Kept by the chat: another chat's field holds its own; a reload finds them.
    await view.field.fill('And the matches?');
    expect(await kept()).toEqual({ [`chats/${one.chat.id}`]: 'And the matches?' });
    await list.row(two.chat.id).click();
    await expect(view.replyEnds).toHaveCount(1);
    await view.expectWords('');
    await list.row(one.chat.id).click();
    await view.expectWords('And the matches?');
    await page.reload();
    await view.expectWords('And the matches?');

    // Taken by the server, the words leave the browser.
    const sent = view.acted('send');
    await view.send.click();
    await sent;
    expect(await kept()).toEqual({});
    await chats.working(one.session);
    await controller.finish(chats.store, one.session, 'success', 'In the box.');
    // The page shows no end for this answer to wait on, and a read of the chat that began while the turn was in flight puts Stop in Send's place as it lands: wait for the server to have ended the turn, then reload so that the page has its read from after the end.
    await expect
      .poll(async () => {
        const response = await page.request.get(`${backendUrl}/api/standalone-chats/${one.chat.id}`);
        expect(response.status(), await response.text()).toBe(200);
        return ((await response.json()) as { answering: boolean }).answering;
      })
      .toBe(false);
    await page.reload();
    await expect(view.send).toBeVisible();

    // While Pilot updates its store the server refuses the message. The refusal is held back until the spec lifts the latency, once the page has been read and typed in while the message is on its way.
    await storeUpdate.make();
    await view.field.fill('And the lighter?');
    const restore = await slowNetwork(page, 600_000);
    await view.send.click();
    await expect(view.standInTexts).toHaveText(['And the lighter?']);
    await view.expectWords('');
    expect(await kept()).toEqual({ [`chats/${one.chat.id}`]: 'And the lighter?' });
    await view.field.pressSequentially('And the fuel?');
    await restore();
    await toastHelper.expectErrorToast('Cannot send a message to Pilot because Pilot is updating');
    await expect(view.standIns).toHaveCount(0);
    await expect(view.messageTexts).toHaveText([one.chat.title, 'And the matches?']);
    await view.expectWords('And the lighter?\nAnd the fuel?');
    expect(await kept()).toEqual({ [`chats/${one.chat.id}`]: 'And the lighter?\nAnd the fuel?' });
  });
});

test.describe("Reading a chat of Chat's", () => {
  test("a reply puts the dot on its row while its chat is not shown at its end; shown there, the chat is seen, its dot gone here and at once on the person's other device; a reply watched as it lands leaves none", async ({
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
    await device.close();
  });

  test("a reply that ends below where the reader scrolled leaves its dot until they scroll to the chat's end; a mark that fails to save is made again the next time the chat shows at its end", async ({
    page,
    people,
    controller,
    chatScreen,
    standaloneChats,
    deploymentSse,
  }) => {
    const subject = makeUnique('subject');
    await people.signIn({ subject });
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Plan the route.'));
    await controller.play(env, session, [text('route', LONG)]);
    await controller.finish(env, session, 'success', 'The route.');
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    const view = chatScreen.chat;
    const dot = chatScreen.list.part(chat.id, 'unread');
    const seen = view.acted('read');
    await chatScreen.list.row(chat.id).click();
    await seen;

    // Scrolled up, a reply that ends below the view puts the dot on its row.
    const up = view.sticky(false);
    await view.body.hover();
    await page.mouse.wheel(0, -600);
    await up;
    await standaloneChats.send(chat.id, 'And the tent?');
    await expect(view.stop).toBeVisible();
    await controller.finish(env, session, 'success', 'The dome.');
    await expect(dot).toBeVisible();

    // Scrolled to the end, it is shown there, its dot gone; the browser's session lacks the editor role, and its mark fails.
    await expectConsoleError(page, /403/);
    await people.withoutRole({ subject });
    const refused = view.refused('read');
    await page.mouse.wheel(0, 100_000);
    await refused;
    await expect(dot).toHaveCount(0);

    // The role back, the chat shown at its end again: the mark made again.
    await people.firstSignIn({ subject });
    expect((await standaloneChats.get(chat.id)).unread).toBe(true);
    const away = view.sticky(false);
    await page.mouse.wheel(0, -600);
    await away;
    await expect(dot).toBeVisible();
    const marked = view.acted('read');
    await page.mouse.wheel(0, 100_000);
    await marked;
    await expect(dot).toHaveCount(0);
    expect((await standaloneChats.get(chat.id)).unread).toBe(false);
  });

  test("keeps the open chat's row in view where a message moves it, down past the list's fold or back to its top", async ({
    page,
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 480 });
    await people.signIn();
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Which tent?'));
    await controller.finish(env, session, 'success', 'The dome.');
    await chats.stock();
    await chatScreen.open();
    const list = chatScreen.list;
    const live = chatScreen.live(chat.id);
    await list.row(chat.id).click();
    await live;
    await expect(list.find).toBeInViewport();

    // Chats newer than it move it down past the list's fold: the rows scroll to keep it in view.
    const newer: string[] = [];
    for (let n = 1; n <= 8; n++) newer.push((await standaloneChats.post({ kind: 'pilot', words: `${makeUnique('Chat')} ${n}` })).id);
    await expect.poll(() => list.ids().then((ids) => ids.slice(0, 9))).toEqual([...newer].reverse().concat(chat.id));
    await expect(list.row(chat.id)).toBeInViewport({ ratio: 1 });
    await expect(list.find).not.toBeInViewport();
    await expect(list.row(newer.at(-1)!)).not.toBeInViewport();

    // A message puts it first again: in view at the list's top.
    const view = chatScreen.chat;
    await view.field.fill('And the pegs?');
    await view.send.click();
    await expect.poll(() => list.ids().then((ids) => ids[0])).toBe(chat.id);
    await expect(list.row(chat.id)).toBeInViewport({ ratio: 1 });
    await working(controller, env);
    await controller.finish(env, session, 'success', 'Twelve.');
  });
});
