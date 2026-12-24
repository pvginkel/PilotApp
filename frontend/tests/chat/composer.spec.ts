/**
 * The Chat tab's composer (F44; the chat mockup's decision 7): Enter breaking the line and
 * Ctrl+Enter sending (F110), the field's name "Message Pilot", Send disabled while the field is
 * empty and while a message is on its way; a message with no chat open starts one, shown in the tab. A message sent stands at the chat's end from its Send,
 * its words out of the field, which takes the next ones, until its record takes its place, shown
 * once throughout and with no fade; a send the server refuses takes it away and puts the words back,
 * over what was typed since (R21). While Pilot answers Send's place is Stop, in every member's
 * composer whoever sent the message, the field not waiting; Stop ends the turn where it is, one
 * stopped before it was sent "· Stopped" too (C13; src/lib/chat/view.test.ts). The focus stays in the field after Send and
 * after Stop, and a message sent takes the chat back to its
 * end, wherever the reader had scrolled. The words are kept in the browser until the server takes
 * them, keyed by the project (F133, D171). In an archived project it takes no message and says why
 * over the box (F128.5). While Pilot updates its store it takes none, the refusal toasted in the API's words and the words
 * kept, and after the update's lift the message starts the chat (F144.2). Its box, its glass over the
 * transcript's foot and the field growing to five lines are composer.browser.test.tsx's and
 * chat-column.browser.test.tsx's, in src/components/chat/.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '4d1f8a26-7c3e-4b95-a0e2-8f6b3c9d1e47';
const text = (id: string, words: string) =>
  JSON.stringify({
    type: 'assistant',
    message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] },
    parent_tool_use_id: null,
    session_id: CONVERSATION,
  });

const UNSENT_KEY = 'pilot.unsent';
const ROUTE = Array.from({ length: 40 }, (_, index) => `Stage ${index + 1}, by the lake.`).join('\n\n');
const ARCHIVED = 'The project is archived: bring it back to message Pilot.';

test.describe('The Chat tab’s composer', () => {
  test('sends with Ctrl+Enter and with Send, Enter breaking the line; the first message starts the chat in the tab, standing in it from its Send under its day, its words out of the field; Send waits while the field is empty and while the message is on its way; the field grows to five lines; the focus stays in it', { tag: '@core' }, async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Composer'), members: [me.handle!] });
    const read = chat.read();
    await timeline.open(project);
    await read;
    await expect(chat.empty).toBeVisible();
    await expect(chat.field).toHaveAccessibleName('Message Pilot');
    await expect(chat.hint).toHaveText('At your service');
    await expect(chat.send).toBeDisabled();
    await expect(chat.send).toHaveAttribute('title', 'Send (Ctrl+Enter)');
    await chat.field.fill('  \n ');
    await expect(chat.send).toBeDisabled();

    // One line at rest, growing to five, then scrolling.
    await chat.field.fill('');
    const rest = (await chat.field.boundingBox())!.height;
    await chat.field.fill(Array.from({ length: 8 }, (_, index) => `Line ${index + 1}`).join('\n'));
    await expect.poll(async () => Math.round((await chat.field.boundingBox())!.height)).toBe(Math.round(rest + 4 * 24));
    await expect(chat.field).toHaveCSS('overflow-y', 'auto');

    await chat.field.fill('Which tent');
    await chat.field.press('Enter');
    await chat.field.pressSequentially('do we take?');
    await chat.expectWords('Which tent\ndo we take?');
    await expect(chat.send).toBeEnabled();

    const opened = await chats.opening(project);
    // The list of chats, which brings the one the message opens, is read a second after it changes.
    const restore = await slowNetwork(page, 1_000);
    const shown = await chat.watchMessages();
    const sent = chat.acted('send');
    await chat.field.press('Control+Enter');
    await expect(chat.standInTexts).toHaveText(['Which tent do we take?']);
    await expect(chat.empty).toHaveCount(0);
    await expect(chat.days).toHaveCount(1);
    await chat.expectWords('');
    await expect(chat.field).not.toHaveAttribute('aria-readonly');
    await expect(chat.field).toBeFocused();
    await expect(chat.send).toBeDisabled();
    await sent;
    await restore();
    const session = await opened();
    await expect(chat.standIns).toHaveCount(0);
    await expect(chat.messageTexts).toHaveText(['Which tent do we take?']);
    await expect(chat.days).toHaveCount(1);
    await expect(chat.empty).toHaveCount(0);
    // On the page from the Send on, once: the stand-in, then its record.
    expect(await shown()).toEqual([
      [0, 0],
      [1, 1],
      [1, 0],
    ]);
    await chat.expectWords('');
    await expect(chat.field).toBeFocused();
    const [started] = (await chats.list(project)).chats;
    const send = (await projects.records(started!.id)).records.find((record) => record.kind === 'send')!;
    expect(send).toMatchObject({ message: 'Which tent\ndo we take?' });

    // While Pilot answers, Stop stands in Send's place; once it is done, Send again.
    await expect(chat.stop).toBeVisible();
    await expect(chat.send).toHaveCount(0);
    await controller.play(chats.store, session, [text('dome', 'The dome.')]);
    await controller.finish(chats.store, session, 'success', 'The dome.');
    await expect(chat.stop).toHaveCount(0);
    await expect(chat.send).toBeDisabled();

    await chat.field.fill('And the stove?');
    const again = chat.acted('send');
    await chat.send.click();
    await again;
    await expect(chat.field).toBeFocused();
    await chat.expectWords('');
    await expect(chat.messageTexts).toHaveText(['Which tent do we take?', 'And the stove?']);
    await chats.working(session);
    await controller.finish(chats.store, session, 'success', 'The gas one.');
    await expect(chat.send).toBeVisible();
  });

  test('puts Stop in Send’s place in every member’s composer while Pilot answers, whoever sent the message; the field does not wait, and Stop ends the turn where it is, the focus in the field', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const bea = await chats.other('Bea Example', makeUnique('bea', 8));
    const project = await projects.make({ name: makeUnique('Stop'), members: [me.handle!, bea.handle] });
    const read = chat.read();
    await timeline.open(project);
    await read;

    const { chat: id, session } = await chats.start(project, 'Survey the campsites.', bea);
    const live = chat.live(id);
    await expect(chat.stop).toBeVisible();
    await expect(chat.stop).toHaveAttribute('title', 'Stop Pilot’s answer');
    await expect(chat.send).toHaveCount(0);
    await live;

    // The next message is written meanwhile; Ctrl+Enter sends nothing while Pilot answers.
    await chat.field.fill('Only the lakeside ones.');
    await chat.field.press('Control+Enter');
    await chat.expectWords('Only the lakeside ones.');
    await expect(chat.messages).toHaveCount(1);

    await controller.play(chats.store, session, [text('first', 'Three sites so far.')]);
    await expect(chat.texts).toHaveText(['Three sites so far.']);
    // The reply's words selected, the caret leaves the field; Stop puts it back after its words.
    await chat.texts.first().selectText();
    const stopped = chat.acted('stop');
    await chat.stop.click();
    await stopped;
    await expect(chat.field).toBeFocused();
    await expect(chat.replyEnds).toContainText(['· Stopped']);
    await expect(chat.stop).toHaveCount(0);
    await expect(chat.send).toBeEnabled();
    await page.keyboard.type(' Please.');
    await chat.expectWords('Only the lakeside ones. Please.');

    // The words written meanwhile go out as the next message of the same chat.
    await chat.send.click();
    await expect(chat.messageTexts).toHaveText(['Survey the campsites.', 'Only the lakeside ones. Please.']);
    await chat.expectWords('');
    await expect(chat.field).toBeFocused();
    await chats.working(session);
    await controller.play(chats.store, session, [text('second', 'The lakeside ones, then.')]);
    await controller.finish(chats.store, session, 'success', 'The lakeside ones, then.');
    await expect(chat.replyEnds).toHaveCount(2);
  });

  test('shows a message at the chat’s end from its Send, after Pilot’s last reply, and its record in its place with no fade, ahead of the server’s answer to the send, the message shown once throughout; the field takes the next words meanwhile, kept in the browser after the ones on their way, and Send waits', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('At once'), members: [me.handle!] });
    const kept = () => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, string>, UNSENT_KEY);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const { chat: id, session } = await chats.start(project, 'Plan the route.');
    const live = chat.live(id);
    await controller.play(chats.store, session, [text('route', 'By the lake.')]);
    await controller.finish(chats.store, session, 'success', 'By the lake.');
    await expect(chat.send).toBeVisible();
    await live;

    // The server's answer to the send comes two seconds after the record its stream brings.
    const restore = await slowNetwork(page, 2_000);
    const shown = await chat.watchMessages();
    await chat.field.fill('And the tent?');
    const sent = chat.acted('send');
    await chat.send.click();
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    await chat.expectWords('');
    await chat.field.pressSequentially('And the stove?');
    await expect(chat.send).toBeDisabled();
    expect(await kept()).toEqual({ [`chat/${project}`]: 'And the tent?\nAnd the stove?' });
    await expect(chat.standIns).toHaveCount(0);
    await expect(chat.messages.last()).toHaveAttribute('data-seq', /^\d+$/);
    await expect(chat.messages.last()).not.toHaveClass(/animate-fade-in/);
    await expect(chat.days).toHaveCount(1);

    await sent;
    await restore();
    await chat.expectWords('And the stove?');
    await expect(chat.field).toBeFocused();
    await expect.poll(kept).toEqual({ [`chat/${project}`]: 'And the stove?' });
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    // After Pilot's reply from the Send on, once: the stand-in, then its record.
    expect(await shown()).toEqual([
      [1, 0],
      [2, 1],
      [2, 0],
    ]);
    await chats.working(session);
    await controller.finish(chats.store, session, 'success', 'The dome.');
    await expect(chat.send).toBeEnabled();
  });

  test('takes the chat back to its end with a message sent, where the reader had scrolled up', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Scrolled'), members: [me.handle!] });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const { session } = await chats.start(project, 'Plan the route.');
    await controller.play(chats.store, session, [text('route', ROUTE)]);
    await controller.finish(chats.store, session, 'success', 'The route.');
    await expect(chat.send).toBeVisible();

    const up = chat.sticky(false);
    await chat.body.hover();
    await page.mouse.wheel(0, -600);
    await up;
    const toEnd = () => chat.body.evaluate((body) => body.scrollHeight - body.scrollTop - body.clientHeight);
    expect(await toEnd()).toBeGreaterThan(100);

    await chat.field.fill('And the tent?');
    const sent = chat.acted('send');
    await chat.send.click();
    await sent;
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    await expect.poll(toEnd).toBeLessThan(2);
    await expect(chat.messages.last()).toBeInViewport();
    await chats.working(session);
    await controller.finish(chats.store, session, 'success', 'The dome.');
    await expect(chat.send).toBeVisible();
  });

  test('keeps the words not sent in the browser, keyed by the project, after a reload too, one while their send is on its way among them, until the server takes them', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Kept'), members: [me.handle!] });
    const other = await projects.make({ name: makeUnique('Other'), members: [me.handle!] });
    const kept = () => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, string>, UNSENT_KEY);
    await timeline.open(project);

    await chat.field.fill('Which stove?');
    expect(await kept()).toEqual({ [`chat/${project}`]: 'Which stove?' });
    await page.reload();
    await chat.expectWords('Which stove?');
    await timeline.open(other);
    await chat.expectWords('');
    await timeline.open(project);
    await chat.expectWords('Which stove?');

    // A send on its way, its answer half a minute off: out of the field, in the browser still.
    const opened = await chats.opening(project);
    const restore = await slowNetwork(page, 30_000);
    await chat.send.click();
    await expect(chat.standInTexts).toHaveText(['Which stove?']);
    await chat.expectWords('');
    expect(await kept()).toEqual({ [`chat/${project}`]: 'Which stove?' });
    // The server takes it, and the page is left before the answer comes. Not a `reload` once the network is
    // restored: restoring it hands a held answer to the page that is still open, which then drops the words.
    const session = await opened();
    const address = page.url();
    await page.goto('about:blank');
    await restore();
    await page.goto(address);
    await chat.expectWords('Which stove?');
    await expect(chat.messageTexts).toHaveText(['Which stove?']);
    await controller.finish(chats.store, session, 'success', 'The gas one.');

    // Sent again, the same words stand in at the chat's end until their own record comes, never on the first's.
    const shown = await chat.watchMessages();
    const sent = chat.acted('send');
    await chat.send.click();
    await sent;
    await expect(chat.messageTexts).toHaveText(['Which stove?', 'Which stove?']);
    await expect.poll(shown).toEqual([
      [1, 0],
      [2, 1],
      [2, 0],
    ]);
    await chat.expectWords('');
    expect(await kept()).toEqual({});
    await chats.working(session);
    await controller.finish(chats.store, session, 'success', 'The gas one.');
  });

  test('takes no message while Pilot updates its store: the refusal toasted, the message that stood in the chat gone from it and its words back in the field, over what was typed since, and kept; after the update’s lift the message starts the chat', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    shell,
    storeUpdate,
    toastHelper,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Updating');
    const project = await projects.make({ name, members: [me.handle!] });
    await storeUpdate.make();
    const read = chat.read();
    await timeline.open(project);
    await read;
    // The gold bar says so while it holds (F144.4).
    await expect(shell.goldBadge('store_update')).toHaveText(/^Pilot is updating since \d\d:\d\d$/);
    const kept = () => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, string>, UNSENT_KEY);

    // The refusal comes two seconds after the Send.
    const restore = await slowNetwork(page, 2_000);
    await chat.field.fill('Which stove?');
    await chat.send.click();
    await expect(chat.standInTexts).toHaveText(['Which stove?']);
    await expect(chat.empty).toHaveCount(0);
    await chat.expectWords('');
    await chat.field.pressSequentially('And which pan?');
    await chat.expectWords('And which pan?');
    await toastHelper.expectErrorToast(`Cannot send a message to Pilot in ${name} because Pilot is updating`);
    await expect(chat.standIns).toHaveCount(0);
    await expect(chat.messages).toHaveCount(0);
    await chat.expectWords('Which stove?\nAnd which pan?');
    expect(await kept()).toEqual({ [`chat/${project}`]: 'Which stove?\nAnd which pan?' });
    await restore();
    await expect(chat.empty).toBeVisible();
    expect((await chats.list(project)).chats).toEqual([]);

    await storeUpdate.lift();
    await expect(shell.goldBadge('store_update')).toHaveCount(0);
    // The chat starts in the store the update reset: `opening()` puts back what its tree held.
    const opened = await chats.opening(project);
    await chat.send.click();
    const session = await opened();
    await chat.expectWords('');
    await expect(chat.messageTexts).toHaveText(['Which stove? And which pan?']);
    await controller.finish(chats.store, session, 'success', 'The gas one.');
  });

  test('takes no message in an archived project and says why, its words kept, until Bring back', async ({
    people,
    projects,
    timeline,
    chat,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Archived'), members: [me.handle!] });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    await chat.field.fill('Shall we go after all?');
    await expect(chat.archived).toHaveCount(0);

    await projects.transition(project, 'archived');
    await expect(chat.archived).toHaveText(ARCHIVED);
    // Over the box.
    const [line, box] = await Promise.all([chat.archived, chat.box].map(async (each) => (await each.boundingBox())!));
    expect(line.y + line.height).toBeLessThanOrEqual(box.y);
    await expect(chat.field).toBeDisabled();
    await chat.expectWords('Shall we go after all?');
    await expect(chat.send).toBeDisabled();

    // Opened again, it reads the same.
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    await expect(chat.archived).toHaveText(ARCHIVED);
    await expect(chat.field).toBeDisabled();

    await projects.transition(project, 'brought_back');
    await expect(chat.archived).toHaveCount(0);
    await expect(chat.field).toBeEnabled();
    await expect(chat.send).toBeEnabled();
  });
});
