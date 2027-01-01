/**
 * A conversation's live transcript at its own address (F150.24), where a work item's session log
 * opens (F69.1): off a phone a popover over the timeline, closed by its cross with no entry in the
 * history. Its head has the caller's environment, the session where the call named one and "Open" or
 * "Closed", and Stop while Pilot answers, taken at once with no question first. Its body is the
 * transcript as a chat's, streamed: the caller's messages on the right under the environment's name,
 * their words Markdown (F186.2), Pilot's replies with the cue, the phantom and each reply's end,
 * ending on "Conversation closed · <time>", at whose end it stays as they come in. An address that
 * names no conversation of the project reads "The conversation did not load", and so does the
 * transcript whose timeline read fails, until a later read lands (F113). The popover's place and
 * size, the session log's, and the head whole are
 * src/components/overlay/conversation-overlay.browser.test.tsx's, a phone's view (F98.4) the
 * conversation-overlay.touch.test.tsx beside it; that a tap on the timeline opens that view and its
 * arrow takes it off is tests/timeline/conversations.spec.ts's.
 */

import { randomUUID } from 'node:crypto';
import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { historyLength } from '../support/history';
import { noServer } from '../support/network';
import { projectAddress } from '../support/projects';
import { conversationAddress } from '../support/page-objects/conversation-page';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its thread.
const THREAD = '3b9e5d71-8a2c-4f06-b1d4-7c6a2e9f0b58';
const line = (value: object) => JSON.stringify({ ...value, session_id: THREAD });
const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });
const blockStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, parent_tool_use_id: null });
const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });

/** An answer longer than the popover's view. */
const LONG = ['Clean, file by file:', '', ...Array.from({ length: 80 }, (_, index) => `${index + 1}. File ${index + 1}, no finding.`)].join('\n');

test.describe('A conversation’s transcript', () => {
  test('opens at its address in a popover over the timeline, its head the caller’s environment, its session and Open, with no field; its cross closes it with no entry in the history', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    conversations,
    conversation,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Transcript'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2', 'ui-sweep-triage');
    const { conversation: id } = await caller.start(project, 'How is the fix going?');

    await conversation.open(project, id);
    await expect(conversation.overlay).toHaveClass(/\bpop\b/);
    await expect(timeline.root).toBeVisible();
    await expect(timeline.root).not.toHaveAttribute('inert');
    await expect(conversation.sub).toHaveText('RecipeBox-2· ui-sweep-triage· Open');
    await expect(conversation.messageTexts).toHaveText(['How is the fix going?']);
    // Read-only: no field, no Send.
    await expect(conversation.overlay.getByRole('textbox')).toHaveCount(0);

    const entries = await historyLength(page);
    await conversation.close.click();
    await expect(conversation.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
    expect(await historyLength(page)).toBe(entries);
  });

  test('streams the conversation as a chat’s — the caller’s messages under the environment’s name, Pilot’s reply with its cue, its phantom and its end — and ends on “Conversation closed · <time>” once its caller ends it, its head Closed', { tag: '@live' }, async ({
    people,
    projects,
    controller,
    chats,
    conversations,
    conversation,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Streamed'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2', 'ui-sweep-triage');
    const { conversation: id, session } = await caller.start(project, 'How is the fix going?');
    await conversation.open(project, id);

    await expect(conversation.cue).toBeVisible();
    await controller.play(chats.store, session, [blockStart(), delta('Two tests ')]);
    await expect(conversation.phantom).toHaveText('Two tests');
    await controller.play(chats.store, session, [delta('to go.'), text('one', 'Two tests to go.')]);
    await expect(conversation.phantom).toHaveCount(0);
    await expect(conversation.texts).toHaveText(['Two tests to go.']);
    await controller.finish(chats.store, session, 'success', 'Two tests to go.');
    // The end line stands before the records are read: read straight after the finish, the last
    // record may be the one before the turn's end, a minute earlier when the finish crosses one.
    await expect(conversation.replyEnds).toHaveCount(1);
    const { records } = await projects.records(id);
    await expect(conversation.replyEnds).toHaveText([clock(records.at(-1)!.at)]);
    await expect(conversation.cue).toHaveCount(0);

    // The caller's next message, and Pilot's answer to it, come in live.
    await conversations.idle(project, id);
    await caller.send(id, 'And the **lint**?');
    await expect(conversation.messageTexts).toHaveText(['How is the fix going?', 'And the lint?']);
    // The caller's words are Markdown, as a person's in a chat.
    await expect(conversation.messageTexts.last().locator('strong')).toHaveText('lint');
    await expect(conversation.names).toHaveText(['RecipeBox-2', 'RecipeBox-2']);
    await chats.working(session);
    await controller.play(chats.store, session, [text('two', LONG)]);
    await controller.finish(chats.store, session, 'success', 'Clean.');
    await expect(conversation.texts).toHaveText(['Two tests to go.', /^Clean, file by file:/]);
    await conversations.idle(project, id);

    await caller.end(id);
    await expect(conversation.state).toHaveText('· Closed');
    expect((await projects.timeline(project)).conversations.find((each) => each.id === id)!.closed_at).not.toBeNull();
    // The line has the time of the close's record, which can be of the minute before `closed_at`.
    await expect(conversation.closed).toHaveCount(1);
    const { records: all } = await projects.records(id);
    await expect(conversation.closed).toHaveText(`Conversation closed · ${clock(all.at(-1)!.at)}`);
    // The answer is longer than the view: the transcript stayed at its end as it came in.
    await expect(conversation.closed).toBeInViewport();
    await expect(conversation.messageTexts.first()).not.toBeInViewport();
    await expect(conversation.stop).toHaveCount(0);
  });

  test('carries Stop while Pilot answers, taken at once with no question first: the turn ends where it is and the conversation stays open, and the caller’s next message brings Stop back', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    controller,
    chats,
    conversations,
    conversation,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Stop'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2');
    const { conversation: id, session } = await caller.start(project, 'Walk me through the fix.');
    await conversation.open(project, id);

    // A session that named none: the environment alone.
    await expect(conversation.session).toHaveCount(0);
    await expect(conversation.sub).toHaveText('RecipeBox-2· Open');
    await expect(conversation.stop).toBeVisible();
    await expect(conversation.stop).toHaveAttribute('title', 'Stop Pilot’s answer');
    await controller.play(chats.store, session, [text('long', 'First, the stylesheet.')]);
    await expect(conversation.texts).toHaveText(['First, the stylesheet.']);

    const stopped = conversation.stopped();
    await conversation.stop.click();
    await stopped;
    await expect(conversation.stop).toHaveCount(0);
    await expect(page.getByRole('dialog', { name: 'Stop' })).toHaveCount(0);
    await expect(conversation.replyEnds).toContainText(['· Stopped']);
    await expect(conversation.state).toHaveText('· Open');
    await expect(conversation.closed).toHaveCount(0);
    const shown = (await projects.timeline(project)).conversations.map((each) => [each.id, each.answering, each.closed_at]);
    expect(shown).toEqual([[id, false, null]]);

    await caller.send(id, 'Shorter, please.');
    await expect(conversation.messageTexts).toHaveText(['Walk me through the fix.', 'Shorter, please.']);
    await expect(conversation.stop).toBeVisible();
    await chats.working(session);
    await controller.finish(chats.store, session, 'success', 'Done.');
    await expect(conversation.stop).toHaveCount(0);
  });

  test('says “The conversation did not load.” at an address that names no conversation of the project, and where the timeline’s read fails under it, drawing the transcript again once a later read lands', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chats,
    conversations,
    conversation,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Failed'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2');
    const { conversation: id, session } = await caller.start(project, 'Is the stock on?');
    await controller.play(chats.store, session, [text('stock', 'Simmering.')]);
    await controller.finish(chats.store, session, 'success', 'Simmering.');
    await conversations.idle(project, id);
    await page.goto(conversationAddress(project, randomUUID()));
    await expect(conversation.failed).toHaveText('The conversation did not load.');
    await expect(conversation.transcript).toHaveCount(0);

    await conversation.open(project, id);
    await expect(conversation.texts).toHaveText(['Simmering.']);

    // The timeline's next read has no server to answer it, and is given up after its tries, some 7 s.
    await expectConsoleError(page, /ERR_BLOCKED_BY_CLIENT/);
    const back = await noServer(page, `/api/projects/ui/projects/${project}/timeline`);
    await timeline.refocus();
    await expect(conversation.failed).toHaveText('The conversation did not load.', { timeout: 20_000 });
    await expect(conversation.transcript).toHaveCount(0);

    await back();
    await timeline.refocus();
    await expect(conversation.failed).toHaveCount(0);
    await expect(conversation.texts).toHaveText(['Simmering.']);
    await expect(conversation.state).toHaveText('· Open');
  });
});
