/**
 * The Chat tab's composer (F44; the chat mockup's decision 7) with the server: Ctrl+Enter and Send
 * send, and a message with no chat open starts one, shown in the tab. A message sent stands at the
 * chat's end from its Send, its words out of the field, until its record takes its place, shown once
 * throughout; a send the server refuses takes it away and puts the words back, over what was typed
 * since (R21). While Pilot answers Send's place is Stop, in every member's composer whoever sent the
 * message; Stop ends the turn where it is, the words written meanwhile staying in the field. The words
 * are kept in the browser until the server takes them, keyed by the project (F133, D171), over a reload
 * and a send on its way as the page is left, and a new version does not reload the page while the field
 * has the focus. While Pilot updates its store it takes no message, the refusal toasted in the API's
 * words and the words kept, and after the update's lift the message starts the chat (F144.2). What the
 * field and its keys do, and an archived project's composer (F128.5), are
 * src/components/chat/project-composer.browser.test.tsx's, a message as it stands in an open chat
 * project-chat-sent.browser.test.tsx's, and the box, its glass and the field's whole lines
 * composer.browser.test.tsx's and chat-column.browser.test.tsx's there; a turn stopped before it was
 * sent is src/lib/chat/view.test.ts's (C13).
 */

import type { UiStateTestEvent } from '@/lib/test/test-events';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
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

test.describe('The Chat tab’s composer', () => {
  test('sends with Ctrl+Enter and with Send: the first message starts the chat in the tab, on the page once from its Send until its record takes its place, its words out of the field and as typed in the record, the next ones written meanwhile left there; Stop stands in Send’s place while Pilot answers', { tag: ['@core', '@cache'] }, async ({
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
    await chat.field.pressSequentially('Which tent');
    await chat.field.press('Enter');
    await chat.field.pressSequentially('do we take?');

    const opened = await chats.opening(project);
    // The server's answer and the chat's records are held on their way until the page has been read and typed in.
    const restore = await slowNetwork(page, 600_000);
    const shown = await chat.watchMessages();
    const asked = page.waitForRequest('**/chat/messages');
    await chat.field.press('Control+Enter');
    await asked;
    await expect(chat.standInTexts).toHaveText(['Which tent do we take?']);
    await expect(chat.empty).toHaveCount(0);
    await expect(chat.days).toHaveCount(1);
    await chat.expectWords('');
    // The field takes the next words while the message is on its way.
    await chat.field.pressSequentially('And the stove?');
    const sent = chat.acted('send');
    await restore();
    await sent;
    const session = await opened();
    await expect(chat.standIns).toHaveCount(0);
    await expect(chat.messageTexts).toHaveText(['Which tent do we take?']);
    // On the page from the Send on, once: the stand-in, then its record.
    expect(await shown()).toEqual([
      [0, 0],
      [1, 1],
      [1, 0],
    ]);
    await expect(chat.days).toHaveCount(1);
    await expect(chat.empty).toHaveCount(0);
    await chat.expectWords('And the stove?');
    await expect(chat.field).toBeFocused();
    const [started] = (await chats.list(project)).chats;
    const send = (await projects.records(started!.id)).records.find((record) => record.kind === 'send')!;
    expect(send).toMatchObject({ message: 'Which tent\ndo we take?' });

    // While Pilot answers, Stop stands in Send's place; once it is done, Send again.
    await expect(chat.stop).toBeVisible();
    await expect(chat.send).toHaveCount(0);
    await controller.finish(chats.store, session, 'success', 'The dome.');
    await expect(chat.stop).toHaveCount(0);

    const again = chat.acted('send');
    await chat.send.click();
    await again;
    await chat.expectWords('');
    await expect(chat.messageTexts).toHaveText(['Which tent do we take?', 'And the stove?']);
    await chats.working(session);
    await controller.finish(chats.store, session, 'success', 'The gas one.');
    await expect(chat.send).toBeVisible();
  });

  test('puts Stop in Send’s place in every member’s composer while Pilot answers, whoever sent the message, and Stop ends the turn where it is, the words written meanwhile still in the field and the next message of the chat', { tag: '@live' }, async ({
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
    await expect(chat.send).toHaveCount(0);
    await live;

    await chat.field.fill('Only the lakeside ones.');
    await controller.play(chats.store, session, [text('first', 'Three sites so far.')]);
    await expect(chat.texts).toHaveText(['Three sites so far.']);
    const stopped = chat.acted('stop');
    await chat.stop.click();
    await stopped;
    await expect(chat.replyEnds).toContainText(['· Stopped']);
    await expect(chat.stop).toHaveCount(0);
    await expect(chat.send).toBeEnabled();
    await chat.expectWords('Only the lakeside ones.');
    await chat.send.click();
    await expect(chat.messageTexts).toHaveText(['Survey the campsites.', 'Only the lakeside ones.']);
    await chat.expectWords('');
    await chats.working(session);
    await controller.play(chats.store, session, [text('second', 'The lakeside ones, then.')]);
    await controller.finish(chats.store, session, 'success', 'The lakeside ones, then.');
    await expect(chat.replyEnds).toHaveCount(2);
  });

  test('keeps the words not sent in the browser, keyed by the project, after a reload too, one while their send is on its way among them, until the server takes them; a new version does not reload the page while the field has the focus', { tag: '@persist' }, async ({
    page,
    backendUrl,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Kept'), members: [me.handle!] });
    const other = await projects.make({ name: makeUnique('Other'), members: [me.handle!] });
    const kept = () => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, string>, UNSENT_KEY);
    await timeline.open(project);
    const { requestId } = await deploymentSse.ensureConnected();
    const deploy = async (version: string) => {
      const response = await page.request.post(`${backendUrl}/api/projects/testing/deployments/version`, { data: { request_id: requestId, version } });
      expect(response.ok()).toBe(true);
    };
    const running = makeUnique('running');
    await deploy(running);
    await deploymentSse.waitForCurrentVersion(running);

    await chat.field.fill('Which stove?');
    expect(await kept()).toEqual({ [`chat/${project}`]: 'Which stove?' });
    // A newer version waits for the field to lose the focus, the page as it was.
    await page.evaluate(() => Object.assign(window, { beforeTheReload: true }));
    const waits = waitTestEvent<UiStateTestEvent>(page, 'ui_state', (event) => event.scope === 'deployment.reload' && event.metadata?.held === 'focus');
    await deploy(makeUnique('newer'));
    await waits;
    await chat.expectWords('Which stove?');
    expect(await page.evaluate(() => 'beforeTheReload' in window)).toBe(true);
    await page.reload();
    await chat.expectWords('Which stove?');
    await timeline.open(other);
    await chat.expectWords('');
    await timeline.open(project);
    await chat.expectWords('Which stove?');

    // A send on its way, its answer held until the page is left: out of the field, in the browser still.
    const opened = await chats.opening(project);
    const restore = await slowNetwork(page, 600_000);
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

    // Sent again and taken, they leave the browser too.
    const sent = chat.acted('send');
    await chat.send.click();
    await sent;
    await expect(chat.messageTexts).toHaveText(['Which stove?', 'Which stove?']);
    await chat.expectWords('');
    expect(await kept()).toEqual({});
    await chats.working(session);
    await controller.finish(chats.store, session, 'success', 'The gas one.');
  });

  test('takes no message while Pilot updates its store: the refusal toasted, the message that stood in the chat gone from it and its words back in the field, over what was typed since, and kept; after the update’s lift the message starts the chat', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    storeUpdate,
    toastHelper,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Updating');
    const project = await projects.make({ name, members: [me.handle!] });
    const read = chat.read();
    await timeline.open(project);
    await read;
    await storeUpdate.make();
    const kept = () => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, string>, UNSENT_KEY);

    await chat.field.fill('Which stove?');
    // The refusal is held on its way until the page has been read and typed in.
    const restore = await slowNetwork(page, 600_000);
    const asked = page.waitForRequest('**/chat/messages');
    await chat.send.click();
    await asked;
    await expect(chat.standInTexts).toHaveText(['Which stove?']);
    await expect(chat.empty).toHaveCount(0);
    await chat.expectWords('');
    await chat.field.pressSequentially('And which pan?');
    await chat.expectWords('And which pan?');
    await restore();
    await toastHelper.expectErrorToast(`Cannot send a message to Pilot in ${name} because Pilot is updating`);
    await expect(chat.standIns).toHaveCount(0);
    await expect(chat.messages).toHaveCount(0);
    await chat.expectWords('Which stove?\nAnd which pan?');
    expect(await kept()).toEqual({ [`chat/${project}`]: 'Which stove?\nAnd which pan?' });
    await expect(chat.empty).toBeVisible();
    expect((await chats.list(project)).chats).toEqual([]);

    await storeUpdate.lift();
    // The chat starts in the store the update reset: `opening()` puts back what its tree held.
    const opened = await chats.opening(project);
    await chat.send.click();
    const session = await opened();
    await chat.expectWords('');
    await expect(chat.messageTexts).toHaveText(['Which stove? And which pan?']);
    await controller.finish(chats.store, session, 'success', 'The gas one.');
  });
});
