/**
 * A conversation of Chat's off a phone (F178.3, F178.4, F181.7), against chats made through Chat's
 * own routes, their replies played on the fake: a row opens its chat at its address, a new entry
 * in the history, its row selected; the head, the title over the row's second line and nothing
 * else; the messages in the project chat's forms, an old quote tag its label alone, an environment
 * chat's reply closing on Claude's mark and a Pilot chat's on Pilot's avatar, each party's cue before
 * its first step, the start's line in it; "· Stopped", and "· Failed" with the reason, a failed start's the controller's words;
 * the whole history across the chat's runs, the Stopped and Resumed dividers where they closed and
 * resumed, a resumed run's reply streaming; another person's message and the reply to it streaming
 * to every viewer, the column sticking to its end while the reply grows; nothing while the
 * transcript's read is under way, and "The chat did not load." while a read fails.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec names its
 * chats uniquely and reads the rows it made, which stand first, being the newest.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { cssColour } from '../support/contrast';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';
import type { Controller } from '../support/controller';
import { ZONE, clock, line, text, LONG } from '../chat/chat-tab/support';

test.use({ timezoneId: ZONE });

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

const dayOf = (at: string) =>
  new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long', timeZone: ZONE }).format(new Date(at));

const blockStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, parent_tool_use_id: null });
const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });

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

/** What stands in the column, in its order, by each part's test id. */
const parts = (lines: Locator) => lines.evaluateAll((each) => each.map((part) => part.getAttribute('data-testid')));

/** The hash of the page's address. */
const hashOf = (page: Page) => page.evaluate(() => window.location.hash);

test.describe("A conversation of Chat's", () => {
  test("a row opens its chat at its address, a new entry, its row selected; the head its title over the row's second line, and nothing else", async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn();
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp', { name: `${env}-name` });
    const words = `${makeUnique('Where')} is the tent that we packed for the long trip up the mountain last summer, and the stove, the lantern and the maps we took along the lake to the far camp?`;
    const pilot = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    const mine = await standaloneChats.inEnvironment(env, '/work/Camp', words);
    await chatScreen.open();
    const list = chatScreen.list;
    await expect(list.selected()).toHaveCount(0);

    // The row is a link to the chat's address; a press opens it, a new entry in the history.
    const path = await page.evaluate(() => window.location.pathname);
    await expect(list.row(mine.chat.id)).toHaveAttribute('href', `${path}#chat/${mine.chat.id}`);
    await list.row(mine.chat.id).click();
    expect(await hashOf(page)).toBe(`#chat/${mine.chat.id}`);
    await expect(list.selected()).toHaveAttribute('data-chat-id', mine.chat.id);
    await expect(list.selected()).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--primary-muted))'));
    await expect(list.selected()).toHaveCSS('border-left-color', await cssColour(page, 'hsl(var(--primary))'));
    // The grid stands: the status mark centred 21.5 px in, as on a row not selected.
    const [row, mark] = [await box(list.row(mine.chat.id)), await box(list.part(mine.chat.id, 'mark'))];
    expect(mark.x + mark.width / 2 - row.x).toBe(21.5);

    // The head: the title, semibold on one line in the row's title size, the whole its tooltip.
    await expect(chatScreen.title).toHaveText(words);
    await expect(chatScreen.title).toHaveAttribute('title', words);
    await expect(chatScreen.title).toHaveCSS('font-weight', '600');
    await expect(chatScreen.title).toHaveCSS('font-size', await list.part(mine.chat.id, 'title').evaluate((title) => getComputedStyle(title).fontSize));
    expect(await chatScreen.title.evaluate((title) => title.scrollWidth > title.clientWidth)).toBe(true);
    // Under it, muted, the row's second line, 2 px under the title in the row's line height.
    await expect(chatScreen.lineEnv).toHaveText(`${env}-name`);
    await expect(chatScreen.lineFolder).toHaveText('Camp');
    await expect(chatScreen.line).toHaveAttribute('title', `${env}-name · Camp`);
    const rowLine = await list.part(mine.chat.id, 'where').evaluate((where) => getComputedStyle(where.parentElement!).lineHeight);
    await expect(chatScreen.line).toHaveCSS('line-height', rowLine);
    await expect(chatScreen.line).toHaveCSS('color', await cssColour(page, 'hsl(var(--muted-foreground))'));
    const [title, under] = [await box(chatScreen.title), await box(chatScreen.line)];
    expect(under.y - (title.y + title.height)).toBeCloseTo(2, 1);
    // No time, no status words, no person and no button.
    await expect(chatScreen.head.locator('time, .avatar, button, [role="img"]')).toHaveCount(0);
    await expect(chatScreen.head).toHaveText(`${words}${env}-nameCamp`);

    // Back is the new chat it was opened from.
    await page.goBack();
    expect(await hashOf(page)).toBe('#chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(list.selected()).toHaveCount(0);

    // A Pilot chat's line: Pilot's mark and "Pilot", its tooltip "Pilot".
    await list.row(pilot.chat.id).click();
    await expect(list.selected()).toHaveAttribute('data-chat-id', pilot.chat.id);
    await expect(chatScreen.title).toHaveText(pilot.chat.title);
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await expect(chatScreen.line).toHaveAttribute('title', 'Pilot');
    await expect(chatScreen.line.locator('svg.icon')).toHaveCount(1);
    await expect(chatScreen.lineEnv).toHaveCount(0);
  });

  test('shows an old quote tag of a message as its label alone, over the message or in it, with nothing to press, since no project is shown', async ({ people, chatScreen, standaloneChats }) => {
    await people.signIn();
    const quote = (label: string) => `<quoted_item id="7">${label}</quoted_item id="7">`;
    const { chat } = await standaloneChats.pilot(`${quote('Which tent?')}\n\n${makeUnique('Is it')} ${quote('the red one')}, then?`);
    await chatScreen.open();
    await chatScreen.list.row(chat.id).click();
    const message = chatScreen.chat.messages;
    await expect(message).toHaveCount(1);
    await expect(message.getByTestId('chat.quote')).toHaveText(['Which tent?', 'the red one']);
    await expect(message.getByRole('button')).toHaveCount(0);
  });

  test("an environment chat's messages: the start's line in the cue, the reply streaming and closing on Claude's mark and its time, “Waiting for Claude” before a later reply; “· Stopped”, and “· Failed” with its reason", { tag: '@core' }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn({ name: 'Ada Example' });
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Which tent do we take?'));
    await chatScreen.open();
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    const view = chatScreen.chat;

    // The person's message on the right under the day, their own with no name; the start's line in the cue.
    await expect(view.messageTexts).toHaveText([chat.title]);
    const sent = (await standaloneChats.records(chat.id)).records.find((each) => each.record.kind === 'send')!.record;
    await expect(view.days).toHaveText([dayOf(sent.at)]);
    await expect(view.names).toHaveCount(0);
    await expect(view.messageEnds.locator('.avatar')).toHaveAttribute('title', 'Ada Example');
    await expect(view.cue).toHaveText('Creating the session');

    // The reply streams, its phantom then its text, and ends on Claude's mark and its time.
    await controller.play(env, session, [blockStart(), delta('The dome ')]);
    await expect(view.phantom).toHaveText('The dome');
    await expect(view.cue).toHaveText('Writing');
    await controller.play(env, session, [delta('is lighter.'), text('one', 'The dome is lighter.')]);
    await expect(view.texts).toHaveText(['The dome is lighter.']);
    await controller.finish(env, session, 'success', 'The dome is lighter.');
    const ended = (await standaloneChats.records(chat.id)).records.at(-1)!.record;
    await expect(view.replyEnds).toHaveText([clock(ended.at)]);
    await expect(view.cue).toHaveCount(0);
    const claude = view.replyEnds.getByTestId('chat.claude');
    await expect(claude).toBeVisible();
    await expect(view.replyEnds.locator('.avatar')).toHaveCount(0);
    // Its symbol alone, 20 px, in the muted ink, with no circle.
    expect(await box(claude)).toMatchObject({ width: 20, height: 20 });
    await expect(claude).toHaveCSS('fill', await cssColour(page, 'hsl(var(--muted-foreground))'));
    await expect(claude).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
    await expect(claude).toHaveCSS('border-radius', '0px');
    await expect(view.replyCopies).toHaveCount(1);

    // A later message: Claude's cue before anything comes; Stopped where it ended so.
    await standaloneChats.send(chat.id, 'And the stove?');
    await expect(view.cue).toHaveText('Waiting for Claude');
    await expect(view.dots).toBeVisible();
    await controller.play(env, session, [text('stove', 'The gas one'), blockStart(), delta('and its ')]);
    await expect(view.phantom).toHaveText('and its');
    await controller.finish(env, session, 'interrupted');
    await expect(view.phantom).toHaveCount(0);
    const stopped = (await standaloneChats.records(chat.id)).records.at(-1)!.record;
    await expect(view.replyEnds.last()).toHaveText(`${clock(stopped.at)}· Stopped`);

    // Failed: its reason in red, "· Failed" by its time.
    await standaloneChats.send(chat.id, 'Carry on.');
    await expect(view.cue).toHaveText('Waiting for Claude');
    await controller.finish(env, session, 'error', 'The model is overloaded.');
    await expect(view.failures).toHaveText(['The model is overloaded.']);
    await expect(view.failures.locator('[class*="text-destructive"]')).toHaveCount(1);
    const failed = (await standaloneChats.records(chat.id)).records.at(-1)!.record;
    await expect(view.replyEnds.last()).toHaveText(`${clock(failed.at)}· Failed`);
    await expect(view.replyEnds.last().getByText('· Failed')).toHaveClass(/text-destructive-text/);
    await expect(view.replyEnds.getByTestId('chat.claude')).toHaveCount(3);
  });

  test("a start that fails ends its turn with the controller's words alone and “· Failed”, the chat staying, stopped", async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    // No file in the folder: the fake holds no such folder, and the start's listing of it fails.
    const chat = await standaloneChats.post({ kind: 'environment', environment_id: env, cwd: '/work/Missing', words: makeUnique('Pitch the tent.') });
    await chatScreen.open();
    await expect(chatScreen.list.part(chat.id, 'mark')).toHaveAttribute('title', 'Stopped');
    await chatScreen.list.row(chat.id).click();
    const view = chatScreen.chat;

    await expect(view.messageTexts).toHaveText([chat.title]);
    await expect(view.failures).toHaveText(["no such file or directory: '/work/Missing'"]);
    const failed = (await standaloneChats.records(chat.id)).records.at(-1)!.record;
    await expect(view.replyEnds).toHaveText([`${clock(failed.at)}· Failed`]);
    await expect(view.cue).toHaveCount(0);
    await expect(view.closed).toHaveCount(0);
  });

  test('its whole history across its runs: the Stopped divider where one closed, the Resumed divider under the message that resumed it, the resumed run\'s reply streaming as it comes, one date divider for the day', async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Survey the campsites.'));
    await controller.play(env, session, [text('sites', 'Three sites so far.')]);
    await controller.finish(env, session, 'success', 'Three sites so far.');
    await chatScreen.open();
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    const view = chatScreen.chat;
    await expect(view.replyEnds).toHaveCount(1);

    // The chat closes: "Stopped · <time>", the time alone today.
    await standaloneChats.close(chat.id);
    await expect(view.closed).toHaveCount(1);
    const close = (await standaloneChats.records(chat.id)).records.at(-1)!.record;
    await expect(view.closed).toHaveText(`Stopped · ${clock(close.at)}`);
    await expect(view.closed).toHaveAttribute('data-cause', 'timeout');
    await expect(chatScreen.list.part(chat.id, 'mark')).toHaveAttribute('title', 'Stopped');

    // The next message resumes it: the message, and under it "Resumed · <time>".
    await standaloneChats.send(chat.id, 'Carry on.');
    const resumed = await working(controller, env);
    await expect(view.messageTexts).toHaveText([chat.title, 'Carry on.']);
    const { runs } = await standaloneChats.records(chat.id);
    expect(runs.map((run) => run.resumes)).toEqual([false, true]);
    await expect(view.root.getByTestId('chat.resumed')).toHaveText(`Resumed · ${clock(runs[1]!.opened_at)}`);
    // Its reply streams as it comes, the turn still under way: the phantom and the cue, then its text.
    await controller.play(env, resumed, [blockStart(), delta('Two more ')]);
    await expect(view.phantom).toHaveText('Two more');
    await expect(view.cue).toHaveText('Writing');
    await controller.play(env, resumed, [delta('by the river.'), text('more', 'Two more by the river.')]);
    await expect(view.texts).toHaveText(['Three sites so far.', 'Two more by the river.']);
    await expect(view.replyEnds).toHaveCount(1);
    await controller.finish(env, resumed, 'success', 'Two more by the river.');
    await expect(view.replyEnds).toHaveCount(2);
    await expect(view.texts).toHaveText(['Three sites so far.', 'Two more by the river.']);

    const history = ['chat.day', 'chat.person', 'chat.answer', 'chat.closed', 'chat.person', 'chat.resumed', 'chat.answer'];
    expect(await parts(view.lines)).toEqual(history);
    // Opened afresh, by Chat's tab, which enters the chat last open, it reads the whole history from its first message.
    await chatScreen.open();
    await expect(chatScreen.list.selected()).toHaveAttribute('data-chat-id', chat.id);
    await expect(view.replyEnds).toHaveCount(2);
    expect(await parts(view.lines)).toEqual(history);
  });

  test("a Pilot chat's reply closes on Pilot's avatar and its time, “Waiting for Pilot” before a later reply", async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which projects wait on me?'));
    await chatScreen.open();
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    const view = chatScreen.chat;

    await controller.play(chats.store, session, [text('none', 'None wait on you.')]);
    await controller.finish(chats.store, session, 'success', 'None wait on you.');
    await expect(view.replyEnds).toHaveCount(1);
    await expect(view.replyEnds.locator('.avatar')).toHaveAttribute('title', 'Pilot');
    await expect(view.replyEnds.getByTestId('chat.claude')).toHaveCount(0);

    await standaloneChats.send(chat.id, 'And tomorrow?');
    await chats.working(session);
    await expect(view.cue).toHaveText('Waiting for Pilot');
    await controller.finish(chats.store, session, 'success', 'The same.');
    await expect(view.cue).toHaveCount(0);
  });

  test("another person's message and the reply to it stream to every viewer as to the sender; the column sticks to its end while the reply grows", async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Plan the route.'));
    await controller.play(env, session, [text('route', 'By the lake.')]);
    await controller.finish(env, session, 'success', 'By the lake.');
    const robin = await chats.other('Robin Invented', makeUnique('robin', 8));
    await chatScreen.open();
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    const view = chatScreen.chat;

    await robin.sendChat(chat.id, 'Every stage, please.');
    await expect(view.messageTexts).toHaveText([chat.title, 'Every stage, please.']);
    await expect(view.names).toHaveText(['Robin Invented']);
    await expect(view.cue).toHaveText('Waiting for Claude');
    await controller.play(env, session, [blockStart(), delta('The route, ')]);
    await expect(view.phantom).toHaveText('The route,');
    await controller.play(env, session, [text('stages', LONG)]);
    await expect(view.phantom).toHaveCount(0);
    await expect(view.texts.last()).toContainText('Stage 30, by the lake.');
    // At its end while it grew.
    await expect.poll(() => view.body.evaluate((body) => body.scrollHeight - body.scrollTop - body.clientHeight)).toBeLessThan(2);
    expect(await view.body.evaluate((body) => body.scrollHeight > body.clientHeight)).toBe(true);
    await controller.finish(env, session, 'success', LONG);
    await expect(view.replyEnds).toHaveCount(2);
  });

  test("nothing stands in the column while the transcript's read is under way; “The chat did not load.” while a read fails, the chat drawn once a later read lands", async ({
    page,
    people,
    controller,
    chatScreen,
    standaloneChats,
  }) => {
    const subject = makeUnique('subject');
    await people.signIn({ subject });
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Is the tent packed?'));
    await controller.play(env, session, [text('packed', 'It is packed.')]);
    await controller.finish(env, session, 'success', 'It is packed.');
    await chatScreen.open();
    const view = chatScreen.chat;

    const restore = await slowNetwork(page, 1_000);
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await expect(view.root).toBeVisible();
    await expect(view.lines).toHaveCount(0);
    await live;
    await restore();
    await expect(view.messageTexts).toHaveText([chat.title]);
    await expect(view.texts).toHaveText(['It is packed.']);

    // The browser's session now lacks the editor role, and the API refuses the chat's next read.
    await page.goBack();
    await expectConsoleError(page, /403/);
    await people.withoutRole({ subject });
    await chatScreen.list.row(chat.id).click();
    await expect(view.failed).toHaveText('The chat did not load.');
    await expect(view.messages).toHaveCount(0);

    // The same person with the role again: the chat is read again as the window regains the focus.
    await people.firstSignIn({ subject });
    await chatScreen.refocus();
    await expect(view.failed).toHaveCount(0);
    await expect(view.messageTexts).toHaveText([chat.title]);
    await expect(view.texts).toHaveText(['It is packed.']);
  });
});
