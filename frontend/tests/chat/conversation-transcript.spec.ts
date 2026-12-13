/**
 * A conversation's live transcript at its own address (F150.24), where a work item's session log
 * opens (F69.1): off a phone the session log's popover over the timeline, in its place and of its
 * size, closed by its cross with no entry in the history; on a phone a view pushed over the tabs
 * (F98.4), Back showing the Timeline. Its head is "Conversation", the conversation's id its
 * tooltip, over the caller's environment in a work item's env chip, going nowhere, on a phone its
 * icon alone with its popover, the session where the call named one and "Open" or "Closed", and Stop while Pilot answers, taken at once with no question
 * first; never Discuss. Its body is the transcript as a chat's, streamed: the caller's messages on
 * the right under the environment's name, their words Markdown (F186.2), Pilot's replies with the cue, the phantom and each
 * reply's end, ending on "Conversation closed · <time>", and stays at the end of a reply longer than
 * its view as it comes in. An address that names no conversation of the project reads "The
 * conversation did not load", and so does the transcript whose timeline read fails, until a later
 * read lands (F113).
 */

import { randomUUID } from 'node:crypto';
import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';
import { conversationAddress } from '../support/page-objects/conversation-page';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

const KUBECODER = 'https://kubecoder.example';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its thread.
const THREAD = '3b9e5d71-8a2c-4f06-b1d4-7c6a2e9f0b58';
const line = (value: object) => JSON.stringify({ ...value, session_id: THREAD });
const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });
const blockStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, parent_tool_use_id: null });
const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });

// A reply longer than the popover's view.
const LONG = ['The fix, step by step:', '', ...Array.from({ length: 80 }, (_, index) => `${index + 1}. Step ${index + 1}, by the lake.`)].join('\n');

test.describe('A conversation’s transcript', () => {
  // Tall enough that the popover stands at its full height.
  test.use({ viewport: { width: 1280, height: 1200 } });

  test('opens at its address in the session log’s popover over the timeline, in its place and of its size; its head is Conversation over the environment’s chip going nowhere, the session and Open, with no Discuss, and its cross closes it with no entry in the history', async ({
    page,
    people,
    projects,
    links,
    timeline,
    sessionLog,
    conversations,
    conversation,
  }) => {
    await links.set({ environment_link_base_url: KUBECODER });
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Transcript'), members: [me.handle!] });
    const work = await projects.startWork(project, { title: 'Surveying the stylesheets', brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    const { caller } = await conversations.caller('RecipeBox-2', 'ui-sweep-triage');
    const { conversation: id } = await caller.start(project, 'How is the fix going?');

    // The session log's popover, for its place and its size.
    await sessionLog.open(project, work);
    const frame = (await sessionLog.overlay.boundingBox())!;

    await conversation.open(project, id);
    expect(await conversation.overlay.boundingBox()).toEqual(frame);
    await expect(conversation.overlay).toHaveClass(/\bpop\b/);
    await expect(timeline.root).not.toHaveAttribute('inert');

    await expect(conversation.title).toHaveText('Conversation');
    await expect(conversation.title).toHaveAttribute('title', `Conversation ${id}`);
    await expect(conversation.title.locator('svg.lucide-phone-incoming')).toHaveCount(1);
    // A work item's env chip, its name and its tooltip, going nowhere though environments link (F93).
    await expect(conversation.environment).toHaveText('RecipeBox-2');
    await expect(conversation.environment).toHaveAttribute('title', 'RecipeBox-2');
    await expect(conversation.environment).toHaveClass(/\bchip\b.*\benv\b/);
    await expect(conversation.sub.locator('a, [role="link"]')).toHaveCount(0);
    await expect(conversation.environmentIcon).toBeHidden();
    await expect(conversation.session).toHaveText('· ui-sweep-triage');
    await expect(conversation.state).toHaveText('· Open');
    await expect(conversation.sub).toHaveText('RecipeBox-2· ui-sweep-triage· Open');
    await expect(conversation.head.getByRole('button', { name: 'Discuss' })).toHaveCount(0);
    await expect(conversation.messageTexts).toHaveText(['How is the fix going?']);
    await expect(conversation.names).toHaveText(['RecipeBox-2']);
    // The caller's name over their messages is the sender's name, plain text, no chip and no link.
    await expect(conversation.names.locator('a, [role="link"], .chip')).toHaveCount(0);
    // Read-only: no field, no Send.
    await expect(conversation.overlay.getByRole('textbox')).toHaveCount(0);

    const entries = await page.evaluate(() => history.length);
    await conversation.close.click();
    await expect(conversation.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
    expect(await page.evaluate(() => history.length)).toBe(entries);
  });

  test('streams the conversation as a chat’s — the caller’s messages under the environment’s name, Pilot’s reply with its cue, its phantom and its end — and ends on “Conversation closed · <time>” once its caller ends it, its head Closed', async ({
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
    await controller.play(chats.store, session, [text('two', 'Clean.')]);
    await controller.finish(chats.store, session, 'success', 'Clean.');
    await expect(conversation.texts).toHaveText(['Two tests to go.', 'Clean.']);
    await conversations.idle(project, id);

    await caller.end(id);
    await expect(conversation.state).toHaveText('· Closed');
    const closedAt = (await projects.timeline(project)).conversations.find((each) => each.id === id)!.closed_at!;
    await expect(conversation.closed).toHaveText(`Conversation closed · ${clock(closedAt)}`);
    await expect(conversation.stop).toHaveCount(0);
  });

  test('carries Stop while Pilot answers, taken at once with no question first: the turn ends where it is and the conversation stays open, and the caller’s next message brings Stop back', async ({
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

  test('stays at the end of a reply longer than its view as the reply comes in, the caller’s message scrolled away above', async ({
    people,
    projects,
    controller,
    chats,
    conversations,
    conversation,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Long'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2');
    const { conversation: id, session } = await caller.start(project, 'Walk me through the fix.');
    await conversation.open(project, id);
    await expect(conversation.messageTexts.first()).toBeInViewport();

    await controller.play(chats.store, session, [text('long', LONG)]);
    await expect(conversation.texts).toHaveCount(1);
    await expect(conversation.texts.getByText('Step 80, by the lake.', { exact: true })).toBeInViewport();
    await expect(conversation.messageTexts.first()).not.toBeInViewport();
    await controller.finish(chats.store, session, 'success', 'Done.');
  });

  test('at an address that names no conversation of the project reads “The conversation did not load”', async ({
    page,
    people,
    projects,
    controller,
    chats,
    conversations,
    conversation,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Nowhere'), members: [me.handle!] });
    const other = await projects.make({ name: makeUnique('Elsewhere'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2');
    const { conversation: id, session } = await caller.start(other, 'Is the stock on?');

    await page.goto(conversationAddress(project, randomUUID()));
    await expect(conversation.failed).toHaveText('The conversation did not load.');
    // Another project's conversation is none of this one's.
    await page.goto(conversationAddress(project, id));
    await expect(conversation.failed).toHaveText('The conversation did not load.');
    await expect(conversation.transcript).toHaveCount(0);
    await controller.finish(chats.store, session, 'success', 'Simmering.');
  });

  test('says “The conversation did not load.” where the timeline’s read fails under it, and draws the transcript again once a later read lands', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chats,
    conversations,
    conversation,
  }) => {
    const subject = makeUnique('subject');
    const me = await people.signIn({ subject });
    const project = await projects.make({ name: makeUnique('Failed'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2');
    const { conversation: id, session } = await caller.start(project, 'Is the stock on?');
    await controller.play(chats.store, session, [text('stock', 'Simmering.')]);
    await controller.finish(chats.store, session, 'success', 'Simmering.');
    await conversations.idle(project, id);
    await conversation.open(project, id);
    await expect(conversation.texts).toHaveText(['Simmering.']);

    // The browser's session now lacks the editor role, and the API refuses the timeline's next read.
    await expectConsoleError(page, /403/);
    await people.withoutRole({ subject });
    await timeline.refocus();
    await expect(conversation.failed).toHaveText('The conversation did not load.');
    await expect(conversation.transcript).toHaveCount(0);

    await people.firstSignIn({ subject });
    await timeline.refocus();
    await expect(conversation.failed).toHaveCount(0);
    await expect(conversation.texts).toHaveText(['Simmering.']);
    await expect(conversation.state).toHaveText('· Open');
  });
});

test.describe('A conversation’s transcript on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('is a view pushed over the tabs, its arrow back and no cross, its head and transcript as off a phone but for the environment’s chip, its icon alone whose tap shows the full name in a popover, and its Stop at once; Back shows the Timeline', async ({
    people,
    projects,
    controller,
    projectHead,
    timeline,
    overlay,
    phoneTabs,
    chats,
    conversations,
    conversation,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Phone'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2', 'ui-sweep-triage');
    const { conversation: id, session } = await caller.start(project, 'How is the fix going?');
    await timeline.open(project);
    const [head, tabs] = [(await projectHead.root.boundingBox())!, (await phoneTabs.root.boundingBox())!];
    await conversation.open(project, id);

    // The whole screen over the head and the tabs.
    await expect(overlay.back).toBeVisible();
    await expect(conversation.close).toHaveCount(0);
    const view = (await conversation.overlay.boundingBox())!;
    expect(view).toMatchObject({ x: 0, y: head.y, width: 390 });
    expect(view.y + view.height).toBe(tabs.y + tabs.height);
    await expect(conversation.title).toHaveText('Conversation');
    await expect(conversation.sub).toHaveText('RecipeBox-2· ui-sweep-triage· Open');
    await expect(conversation.head.getByRole('button', { name: 'Discuss' })).toHaveCount(0);
    await expect(conversation.messageTexts).toHaveText(['How is the fix going?']);
    await expect(conversation.names).toHaveText(['RecipeBox-2']);

    // The environment's chip is its icon alone, as a work item's on a phone; its tap shows the full name under it, on the screen.
    await expect(conversation.environment.locator('.chip-label')).toBeHidden();
    await expect(conversation.environmentIcon).toHaveAccessibleName('RecipeBox-2');
    await conversation.environmentIcon.tap();
    await expect(conversation.environmentPopover).toHaveText('RecipeBox-2');
    const [under, pop] = await Promise.all([conversation.environmentIcon.boundingBox(), conversation.environmentPopover.boundingBox()]);
    expect(pop!.y).toBeGreaterThan(under!.y + under!.height);
    expect(pop!.x).toBeGreaterThanOrEqual(0);
    expect(pop!.x + pop!.width).toBeLessThanOrEqual(390);
    await conversation.environmentIcon.tap();
    await expect(conversation.environmentPopover).toHaveCount(0);

    await controller.play(chats.store, session, [text('one', 'Two tests to go.')]);
    await expect(conversation.texts).toHaveText(['Two tests to go.']);
    const stopped = conversation.stopped();
    await conversation.stop.tap();
    await stopped;
    await expect(conversation.stop).toHaveCount(0);
    await expect(conversation.replyEnds).toContainText(['· Stopped']);
    await expect(conversation.state).toHaveText('· Open');

    await overlay.back.tap();
    await expect(conversation.overlay).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
  });
});
