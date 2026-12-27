/**
 * The side panel's Chat tab (F38, F40, F44), on 008's rendering of a reply. It shows the project's
 * latest chat, streamed: each person's message, their name from the project's members and their
 * avatar under it (F38.2), and Pilot's reply bare in the column, the server's lines while the session
 * comes up in the cue alone (F40.2), the phantom while a block streams (F40.4), then the reply as it
 * was said, over his avatar, a failed turn's reason in its place (F44). A chat that opens while the
 * tab shows comes in; another person's turn streams to every viewer alike. A link of Pilot's own in a
 * reply is read on the server, and so is each in the copy of the reply, the full one there (F185.4);
 * and a message sent from this page has its Thinking counted from its Send, by the page's clock (C2).
 * What each of these is drawn as is the unit suite's, in src/components/chat/: a chat in its column
 * chat-section.browser.test.tsx's and chat-column.browser.test.tsx's, a person's message
 * person-message.browser.test.tsx's and person-message-words.browser.test.tsx's, a reply's end and its
 * copy reply-end.browser.test.tsx's, the cue's count reply-cue.browser.test.tsx's. Which tab the panel
 * opens on is tests/projects/panel.spec.ts's.
 */

import { test, expect } from '../../support/fixtures';
import { allowClipboard, copied, expectCopied } from '../../support/clipboard';
import { makeUnique } from '../../support/helpers';
import { line, text } from './support';

const blockStart = (type: 'text' | 'thinking' = 'text') =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type, [type]: '' } }, parent_tool_use_id: null });
const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });

test.describe('The Chat tab', () => {
  test('streams a chat that opens while it shows: the person’s message over their avatar, the server’s lines in the cue alone, the phantom, then the reply over Pilot’s avatar', { tag: ['@core', '@live'] }, async ({
    people,
    projects,
    controller,
    timeline,
    panel,
    chat,
    chats,
  }) => {
    const me = await people.signIn({ name: 'Ada Example' });
    const project = await projects.make({ name: makeUnique('Chat'), members: [me.handle!] });
    const read = chat.read();
    await timeline.open(project);
    await read;
    await expect(panel.head.getByRole('tab')).toHaveText(['Chat', 'Documents']);
    await expect(chat.empty).toBeVisible();

    const { session } = await chats.start(project, 'Which tent do we take?');
    await expect(chat.messageTexts).toHaveText(['Which tent do we take?']);
    await expect(chat.empty).toHaveCount(0);
    await expect(chat.messageEnds.locator('.avatar')).toHaveAttribute('title', 'Ada Example');
    // The server's lines while the session comes up show in the cue, and nowhere else.
    await expect(chat.cue).toHaveText('Creating the session');
    await expect(chat.texts).toHaveCount(0);
    await expect(chat.replyEnds).toHaveCount(0);

    await controller.play(chats.store, session, [blockStart(), delta('The dome ')]);
    await expect(chat.phantom).toHaveText('The dome');
    await expect(chat.cue).toHaveText('Writing');
    await controller.play(chats.store, session, [delta('is lighter.'), text('one', 'The dome is lighter.')]);
    await expect(chat.phantom).toHaveCount(0);
    await expect(chat.texts).toHaveText(['The dome is lighter.']);
    await controller.finish(chats.store, session, 'success', 'The dome is lighter.');
    await expect(chat.replyEnds.locator('.avatar')).toHaveAttribute('title', 'Pilot');
    await expect(chat.cue).toHaveCount(0);
  });

  test('streams another person’s turn to the viewer as to them, their name under their message; a link of Pilot’s own in the reply is its thing’s name while it streams in, and the full one in the reply’s copy; the viewer’s own message counts Thinking from its Send by this page’s clock, and a failed turn says why', { tag: '@live' }, async ({
    context,
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    toastHelper,
  }) => {
    await allowClipboard(context);
    const me = await people.signIn({ name: 'Ada Example' });
    const bea = await chats.other('Bea Example', makeUnique('bea', 8));
    const project = await projects.makeWithSession({ name: makeUnique('Watched'), members: [me.handle!, bea.handle] });
    const decision = await projects.place(project, { kind: 'decision', title: 'Which tent?', text: 'Which one?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n' });
    const { link } = await projects.item(project, decision);
    // The brain's short link: the ids alone.
    const short = link.replace(/-[^/]*$/, '');
    expect(short).toMatch(/\/items\/\d+$/);
    await page.clock.install();
    const read = chat.read();
    await timeline.open(project);
    await read;

    const { chat: id, session } = await chats.start(project, 'Which tent do we take?', bea);
    const live = chat.live(id);
    await expect(chat.messageTexts).toHaveText(['Which tent do we take?']);
    await expect(chat.names).toHaveText(['Bea Example']);
    await expect(chat.messageEnds.locator('.avatar')).toHaveAttribute('title', 'Bea Example');
    await expect(chat.cue).toHaveText('Creating the session');
    await live;
    await controller.play(chats.store, session, [blockStart(), delta(`Answer ${short} first`)]);
    await expect(chat.phantom.getByTestId('reference')).toHaveText('Which tent?');
    const reply = `Answer [the tent](${short}) first, then ${short}. See https://example.com/tents.`;
    await controller.play(chats.store, session, [text('one', reply)]);
    await controller.finish(chats.store, session, 'success', reply);
    await expect(chat.texts.getByTestId('reference')).toHaveText(['the tent', 'Which tent?']);
    await expect(chat.replyEnds).toHaveCount(1);
    await chat.replyCopies.click();
    await expectCopied(page, chat.replyCopies, 'Reply copied');
    expect(await copied(page)).toBe(`Answer [the tent](${link}) first, then ${link}. See https://example.com/tents.`);
    // It lies over Send, which would wait for it to go by itself.
    await toastHelper.dismissToast();

    // This page's clock an hour ahead of the server's: counted from its record, the Send would read an hour.
    // eslint-disable-next-line no-restricted-properties -- The page's own clock, read to set it.
    await page.clock.setSystemTime((await page.evaluate(() => Date.now())) + 60 * 60_000);
    await chat.field.fill('Then the dome it is.');
    await chat.send.click();
    await expect(chat.messageTexts).toHaveText(['Which tent do we take?', 'Then the dome it is.']);
    await expect(chat.names).toHaveText(['Bea Example']);
    await chats.working(session);
    await controller.play(chats.store, session, [blockStart('thinking')]);
    // Its seconds go on.
    await expect(chat.cue).toHaveText(/^Thinking · [1-9]\d* s$/);
    await controller.finish(chats.store, session, 'error', 'The model is overloaded.');
    await expect(chat.failures).toHaveText(['The model is overloaded.']);
    await expect(chat.replyEnds.last()).toContainText('· Failed');
  });
});
