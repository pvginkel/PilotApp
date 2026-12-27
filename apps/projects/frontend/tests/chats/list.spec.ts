/**
 * Chat's list of chats off a phone (F178.1, F178.2), against chats made through Chat's own routes,
 * their replies played on the fake: the rows newest first, twenty at a time, "<n> more", the server's
 * find over every chat, its line of no match and Esc; the list following, with no reload, a chat
 * another person starts, a message, a reply's end, a title and a rename; "The chats did not load."
 * while a read fails, and not while the first is under way, with "The chat did not load." in the chat
 * open beside it, and both read again as the window regains the focus. The list as it is drawn is
 * chat-list.browser.test.tsx's, a row chat-row.browser.test.tsx's.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec names its
 * chats uniquely and reads the rows it made, which stand first, being the newest.
 */

import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique } from '../support/helpers';

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

test.describe("Chat's list", () => {
  test('newest first, twenty at a time, "<n> more" showing the next twenty; the find over every chat, paged alike; no match; Esc clears it', { tag: '@wire' }, async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn();
    // Marks the page once "The chats did not load." stands, for however short a while.
    await page.addInitScript(() => {
      new MutationObserver(() => {
        if (document.querySelector('[data-testid="chats.list.failed"]') !== null) document.documentElement.dataset.saidFailed = '';
      }).observe(document, { childList: true, subtree: true });
    });
    const token = makeUnique('Page');
    const env = stem();
    const repo = makeUnique('Repo');
    await controller.addEnvironment(env, `example/${repo}`, { name: `${env}-camp` });
    const camp = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Tents'));
    await chats.stock();
    const ids: string[] = [];
    for (let n = 1; n <= 21; n++) ids.push((await standaloneChats.post({ kind: 'pilot', words: `${token} chat ${n}` })).id);
    const newest = [...ids].reverse();

    await chatScreen.open();
    const list = chatScreen.list;
    await expect(list.rows).toHaveCount(20);
    expect(await list.ids()).toEqual(newest.slice(0, 20));
    await expect(list.more).toHaveText(/^\d+ more$/);
    // Not said while the first read was under way.
    await expect(page.locator('html[data-said-failed]')).toHaveCount(0);

    // The find, paged alike.
    await list.find.fill(token.toLowerCase());
    await expect(list.more).toHaveText('1 more');
    expect(await list.ids()).toEqual(newest.slice(0, 20));
    await list.more.click();
    await expect(list.rows).toHaveCount(21);
    expect(await list.ids()).toEqual(newest);
    await expect(list.more).toHaveCount(0);

    // A text no chat holds.
    await list.find.fill(`${token}-none`);
    await expect(list.none).toHaveText(`No chat matches “${token}-none”`);
    await expect(list.rows).toHaveCount(0);

    // The environment's repository and name; "Pilot" for a chat with Pilot.
    await list.find.fill(repo.toLowerCase());
    await expect(list.rows).toHaveCount(1);
    expect(await list.ids()).toEqual([camp.chat.id]);
    await list.find.fill(`${env}-camp`);
    await expect(list.rows).toHaveCount(1);
    expect(await list.ids()).toEqual([camp.chat.id]);
    await list.find.fill('pilot');
    await expect.poll(() => list.ids().then((listed) => listed[0])).toBe(newest[0]);
    expect(await list.ids()).not.toContain(camp.chat.id);

    // Esc clears it: every chat, from its first page.
    await list.find.press('Escape');
    await expect(list.find).toHaveValue('');
    await expect.poll(() => list.ids().then((listed) => listed.slice(0, 20))).toEqual(newest.slice(0, 20));
    await expect(list.rows).toHaveCount(20);
  });

  test('follows with no reload a chat another person starts, a message, a reply’s end, a title and a rename', { tag: ['@core', '@live'] }, async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
    deploymentSse,
  }) => {
    await people.signIn({ name: 'Riley Invented' });
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp', { name: `${env}-name` });
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    const list = chatScreen.list;
    const first = () => list.ids().then((listed) => listed[0]);

    // Another person's chat: first, theirs alone, with no dot for someone not in it.
    const other = await chats.other('Morgan Invented', makeUnique('m', 8));
    const theirs = await standaloneChats.pilot(makeUnique('Is the stove packed?'), other);
    await expect.poll(first).toBe(theirs.chat.id);
    await expect(list.part(theirs.chat.id, 'people').locator('.avatar')).toHaveAttribute('title', 'Morgan Invented');
    await expect(list.part(theirs.chat.id, 'mark')).toHaveClass(/\banswering\b/);
    await expect(list.part(theirs.chat.id, 'where.pilot')).toHaveText('Pilot');
    await expect(list.part(theirs.chat.id, 'time')).toHaveText(/^\d{2}:\d{2}$/);

    // One of mine, first then.
    const mine = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Where is the tent?'));
    await expect.poll(first).toBe(mine.chat.id);

    // A reply's end, with the title KubeCoder reports for it.
    const titled = makeUnique('The tent');
    await controller.title(env, mine.session, titled);
    await controller.finish(env, mine.session, 'success', 'By the door.');
    await expect(list.part(mine.chat.id, 'title')).toHaveText(titled);
    await expect(list.part(mine.chat.id, 'mark')).not.toHaveClass(/\banswering\b/);
    await expect(list.part(mine.chat.id, 'unread')).toBeVisible();
    await expect(list.part(theirs.chat.id, 'unread')).toHaveCount(0);

    // A message to theirs puts it first, its people the two in the order of their first message.
    await controller.finish(chats.store, theirs.session, 'success', 'It is.');
    await expect(list.part(theirs.chat.id, 'mark')).not.toHaveClass(/\banswering\b/);
    await standaloneChats.send(theirs.chat.id, 'And the matches?');
    await expect.poll(first).toBe(theirs.chat.id);
    await expect(list.part(theirs.chat.id, 'people').locator('.avatar')).toHaveText(['MI', 'RI']);

    // A stopped chat takes a message, which resumes it.
    await standaloneChats.close(mine.chat.id);
    await expect(list.part(mine.chat.id, 'mark')).toHaveAttribute('title', 'Stopped');
    await standaloneChats.send(mine.chat.id, 'And the pegs?');
    await expect.poll(first).toBe(mine.chat.id);
    await expect(list.part(mine.chat.id, 'mark')).toHaveAttribute('title', 'Running');

    // The environment renamed.
    await controller.rename(env, `${env}-renamed`);
    await expect(list.part(mine.chat.id, 'where.env')).toHaveText(`${env}-renamed`);
    await expect(list.part(mine.chat.id, 'where')).toHaveAttribute('title', `${env}-renamed · Camp`);
  });

  test('says “The chats did not load.” while a read fails, and “The chat did not load.” in the chat open, and reads both again as the window regains the focus', { tag: '@cache' }, async ({
    people,
    standaloneChats,
    chatScreen,
    page,
  }) => {
    const subject = makeUnique('subject');
    await people.signIn({ subject });
    const made = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    await chatScreen.open();
    await expect(chatScreen.list.row(made.chat.id)).toBeVisible();

    // The browser's session now lacks the editor role, and the API refuses the reads of the chat a row opens and the list's next.
    await expectConsoleError(page, /403/);
    await people.withoutRole({ subject });
    await chatScreen.list.row(made.chat.id).click();
    const { failed, messages, messageTexts } = chatScreen.chat;
    await expect(failed).toHaveText('The chat did not load.');
    await expect(messages).toHaveCount(0);
    await chatScreen.refocus();
    await expect(chatScreen.list.failed).toHaveText('The chats did not load.');
    await expect(chatScreen.list.rows).toHaveCount(0);

    await people.firstSignIn({ subject });
    await chatScreen.refocus();
    await expect(chatScreen.list.failed).toHaveCount(0);
    await expect(chatScreen.list.row(made.chat.id)).toBeVisible();
    await expect(failed).toHaveCount(0);
    await expect(messageTexts).toHaveText([made.chat.title]);
  });
});
