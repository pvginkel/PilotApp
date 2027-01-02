/**
 * A conversation of Chat's off a phone (F178.3, F178.4, F181.7), against chats made through Chat's
 * own routes, their replies played on the fake: a row opens its chat at its address, a new entry
 * in the history, its row selected; an environment chat's reply streaming from the start's line in
 * the cue to its end, and a later one failing with its reason; the whole history across the chat's
 * runs, the Stopped and Resumed dividers where they closed and resumed, a resumed run's reply
 * streaming, and its first words where they come before any read has the run; another person's
 * message and the reply to it streaming to every viewer, the column sticking to its end while the
 * reply grows. The head and the messages as they are drawn, a Pilot
 * chat's among them, a turn stopped, a start that failed and the column before its first read are
 * chat-conversation.browser.test.tsx's; "The chat did not load." is list.spec.ts's.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec names its
 * chats uniquely and reads the rows it made, which stand first, being the newest.
 */

import type { Locator } from '@playwright/test';
import { sessionOf } from '@/lib/channel-names';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { Controller } from '../support/controller';
import { holdAnswers } from '../support/network';
import { ZONE, blockStart, clock, delta, text, LONG } from '../chat/chat-tab/support';

test.use({ timezoneId: ZONE });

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

/** What stands in the column, in its order, by each part's test id. */
const parts = (lines: Locator) => lines.evaluateAll((each) => each.map((part) => part.getAttribute('data-testid')));

test.describe("A conversation of Chat's", () => {
  test("a row opens its chat at its address, a new entry, its row selected, the head its title over where it runs; Back shows the new chat it was opened from", { tag: '@flow' }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn();
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp', { name: `${env}-name` });
    // A quote's tag, as an old message has one: its label alone, with nothing to press, since Chat shows no project.
    const pilot = await standaloneChats.pilot(`${makeUnique('Is the stove packed?')} <quoted_item id="7">Which stove?</quoted_item id="7">`);
    const mine = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Where is the tent?'));
    await chatScreen.open();
    const list = chatScreen.list;
    await expect(list.selected()).toHaveCount(0);

    // The row is a link to the chat's address; a press opens it, a new entry in the history.
    await expect(list.row(mine.chat.id)).toHaveAttribute('href', `/projects/chat/${mine.chat.id}`);
    await list.row(mine.chat.id).click();
    await expect(page).toHaveURL(`/projects/chat/${mine.chat.id}`);
    await expect(list.selected()).toHaveAttribute('data-chat-id', mine.chat.id);
    await expect(chatScreen.title).toHaveText(mine.chat.title);
    await expect(chatScreen.line).toHaveAttribute('title', `${env}-name · Camp`);

    // Back is the new chat it was opened from.
    await page.goBack();
    await expect(page).toHaveURL('/projects/chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(list.selected()).toHaveCount(0);

    await list.row(pilot.chat.id).click();
    await expect(list.selected()).toHaveAttribute('data-chat-id', pilot.chat.id);
    await expect(chatScreen.title).toHaveText(pilot.chat.title);
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await expect(chatScreen.chat.quotes).toHaveText('Which stove?');
    await expect(chatScreen.chat.messages.getByRole('button')).toHaveCount(0);
  });

  test("an environment chat's reply streams from the start's line in the cue to its end, closed on Claude's mark and its time; a later one that fails, on its reason and “· Failed”", { tag: ['@core', '@live'] }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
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

    // The person's message, then the start's line in the cue.
    await expect(view.messageTexts).toHaveText([chat.title]);
    await expect(view.messageEnds.locator('.avatar')).toHaveAttribute('title', 'Ada Example');
    await expect(view.cue).toHaveText('Creating the session');

    // The reply streams, its phantom then its text, and ends on Claude's mark and its time.
    await controller.play(env, session, [blockStart(), delta('The dome ')]);
    await expect(view.phantom).toHaveText('The dome');
    await expect(view.cue).toHaveText('Writing');
    await controller.play(env, session, [delta('is lighter.'), text('one', 'The dome is lighter.')]);
    await expect(view.texts).toHaveText(['The dome is lighter.']);
    await controller.finish(env, session, 'success', 'The dome is lighter.');
    // The end line stands before the records are read: read straight after the finish, the last
    // record may be the one before the turn's end, a minute earlier when the finish crosses one.
    await expect(view.replyEnds).toHaveCount(1);
    const ended = (await standaloneChats.records(chat.id)).records.at(-1)!.record;
    await expect(view.replyEnds).toHaveText([clock(ended.at)]);
    await expect(view.replyEnds.getByTestId('chat.claude')).toBeVisible();
    await expect(view.cue).toHaveCount(0);

    // A later one fails: the reason the server has for it.
    await standaloneChats.send(chat.id, 'Carry on.');
    await expect(view.cue).toHaveText('Waiting for Claude');
    await controller.finish(env, session, 'error', 'The model is overloaded.');
    await expect(view.failures).toHaveText(['The model is overloaded.']);
    await expect(view.replyEnds.last()).toContainText('· Failed');
  });

  test('its whole history across its runs: the Stopped divider as it closes, the Resumed divider under the message that resumes it, the resumed run\'s reply streaming as it comes, and the same opened afresh', { tag: '@live' }, async ({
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

    // The chat closes.
    await standaloneChats.close(chat.id);
    await expect(view.closed).toHaveText(/^Stopped · /);
    await expect(chatScreen.list.part(chat.id, 'mark')).toHaveAttribute('title', 'Stopped');

    // The next message resumes it, in a run of its own.
    await standaloneChats.send(chat.id, 'Carry on.');
    const resumed = await working(controller, env);
    await expect(view.messageTexts).toHaveText([chat.title, 'Carry on.']);
    await expect(view.root.getByTestId('chat.resumed')).toHaveText(/^Resumed · /);
    // Its reply streams as it comes, the turn still under way: the phantom and the cue, then its text.
    await controller.play(env, resumed, [blockStart(), delta('Two more ')]);
    await expect(view.phantom).toHaveText('Two more');
    await expect(view.cue).toHaveText('Writing');
    await controller.play(env, resumed, [delta('by the river.'), text('more', 'Two more by the river.')]);
    await expect(view.texts).toHaveText(['Three sites so far.', 'Two more by the river.']);
    await expect(view.replyEnds).toHaveCount(1);
    await controller.finish(env, resumed, 'success', 'Two more by the river.');
    await expect(view.replyEnds).toHaveCount(2);

    // Opened afresh, by Chat's tab, which enters the chat last open, it reads the whole history from its first message.
    await chatScreen.open();
    await expect(chatScreen.list.selected()).toHaveAttribute('data-chat-id', chat.id);
    await expect(view.replyEnds).toHaveCount(2);
    expect(await parts(view.lines)).toEqual(['chat.day', 'chat.person', 'chat.answer', 'chat.closed', 'chat.person', 'chat.resumed', 'chat.answer']);
  });

  test('a run that begins is heard by the chat’s own event, before any read has it, so that its reply streams in from its first words', { tag: '@live' }, async ({
    page,
    people,
    controller,
    chatScreen,
    standaloneChats,
    hearing,
  }) => {
    await people.signIn();
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp');
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Survey the lakes.'));
    await controller.finish(env, session, 'success', 'Two lakes so far.');
    await standaloneChats.close(chat.id);
    await chatScreen.open();
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    const view = chatScreen.chat;

    // Every read of the records from here on is under way until the run has said its first words.
    const land = await holdAnswers(page, `/api/projects/ui/chat/${chat.id}/records`);
    await standaloneChats.send(chat.id, 'Carry on.');
    const resumed = await working(controller, env);
    await hearing.live(sessionOf((await standaloneChats.records(chat.id)).runs.at(-1)!.id));
    await controller.play(env, resumed, [blockStart(), delta('One more ')]);
    await land();
    await expect(view.phantom).toHaveText('One more');
    await controller.finish(env, resumed, 'success', 'One more by the river.');
    await expect(view.replyEnds).toHaveCount(2);
  });

  test("another person's message and the reply to it stream to every viewer as to the sender; the column sticks to its end while the reply grows", { tag: '@live' }, async ({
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
});
