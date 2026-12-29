/**
 * A new chat up to its first Send off a phone (F179.1 to F179.3, F178.6), against the fake: New
 * chat over an open chat opens the picker as a modal over the column, its cross and Esc leaving
 * everything as it was, and a pick opens a new chat at `#chat/new`, a new entry, with nothing in
 * the column, no row selected, the text typed for a new chat before cleared and the focus in its
 * field. A new chat with nothing picked is src/components/chats/chat-screen-picker.browser.test.tsx's,
 * on a phone picker.spec.ts's, and its composer disabled whole
 * src/components/chat/composer.browser.test.tsx's. The `…` menu of the model and the effort, from
 * the server's offer; how it opens, shows a pick and closes is
 * src/components/chat/runs-on-menu.browser.test.tsx's. Send makes the chat on the pick, the model
 * and the effort: the message at the column's end from the press, the chat the list's first row, its
 * address in the new chat's entry, the environment's start in the cue, then the session's, then the
 * reply; a Send the server refuses makes nothing and puts the words back, as a message refused in a
 * chat that exists does; a start that fails ends the turn with its reason, the chat staying, stopped.
 * The environment's start, which a folder's pick asks as it lands, goes on in the background: one
 * that failed shows nothing before the Send, which starts the environment again, and one still under
 * way the Send joins, on the server (backend/tests/services/environment_person_start/). A pick the page
 * form completes while the modal stands waits, asking no start, and lands as the modal closes; what
 * else becomes of it is src/hooks/use-new-chat.browser.test.tsx's.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, and its fleet their
 * environments, so a spec names its chats and environments uniquely.
 */

import type { Page, Request } from '@playwright/test';
import { apiParts } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitForUiState } from '../support/helpers';
import { slowNetwork } from '../support/network';
import type { Controller } from '../support/controller';
import { line, text } from '../chat/chat-tab/support';

const UNSENT_KEY = 'pilot.unsent';

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

/** The environments whose start the page asks from now on, in order. */
function starts(page: Page): string[] {
  const asked: string[] = [];
  const startOf = apiParts('/api/projects/ui/environments/*/start');
  page.on('request', (request: Request) => {
    if (request.method() === 'POST') asked.push(...(startOf(new URL(request.url()).pathname) ?? []));
  });
  return asked;
}

/** The answer to the environment's start, once the page asks it. */
const startAnswer = (page: Page, id: string): Promise<{ env_id: string; state: string }> =>
  page
    .waitForResponse((response) => response.request().method() === 'POST' && new URL(response.url()).pathname === `/api/projects/ui/environments/${id}/start`)
    .then((response) => response.json() as Promise<{ env_id: string; state: string }>);

/** The hash of the page's address. */
const hashOf = (page: Page) => page.evaluate(() => window.location.hash);

/** The words not sent, as the browser keeps them, by their composer's key. */
const kept = (page: Page) => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, string>, UNSENT_KEY);

const blockStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, parent_tool_use_id: null });
const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });

/** The session of the environment's that works on a turn, once one does. */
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

/** An environment of yours, running and named `<id>-name`, its repository's folder `/work/<Name>` the one its folder read gives; its id. */
async function environment(controller: Controller, name: string): Promise<string> {
  const id = stem();
  await controller.addEnvironment(id, `example/${name}`, { name: `${id}-name` });
  return id;
}

test.describe('New chat', () => {
  test('over an open chat opens the modal, its cross and Esc leaving everything as it was; a pick opens a new chat at #chat/new, a new entry, the text typed for a new chat before cleared and the focus in its field', { tag: '@flow' }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn();
    const env = await environment(controller, 'Camp');
    const chat = await standaloneChats.post({ kind: 'environment', environment_id: env, cwd: '/work/Missing', words: makeUnique('Which tent?') });
    await chatScreen.open();
    const list = chatScreen.list;
    const view = chatScreen.chat;
    await list.row(chat.id).click();
    await expect(chatScreen.title).toHaveText(chat.title);

    // The modal over the column, "Chat with Pilot" its first row; its cross and Esc change nothing.
    await list.newChat.click();
    await expect(chatScreen.modal.root).toHaveAttribute('role', 'dialog');
    await expect(chatScreen.modal.list.locator('.ep-row').first()).toHaveText('Chat with Pilot');
    await chatScreen.modal.close.click();
    await expect(chatScreen.modal.root).toHaveCount(0);
    await list.newChat.click();
    await page.keyboard.press('Escape');
    await expect(chatScreen.modal.root).toHaveCount(0);
    expect(await hashOf(page)).toBe(`#chat/${chat.id}`);
    await expect(chatScreen.title).toHaveText(chat.title);
    await expect(list.selected()).toHaveAttribute('data-chat-id', chat.id);

    // A pick: a new chat at #chat/new, a new entry; its head "New chat" over Pilot, no row selected, the column empty.
    await list.newChat.click();
    await chatScreen.modal.pilot.click();
    await expect(chatScreen.modal.root).toHaveCount(0);
    expect(await hashOf(page)).toBe('#chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await expect(list.selected()).toHaveCount(0);
    await expect(view.lines).toHaveCount(0);
    await expect(chatScreen.picker.root).toHaveCount(0);
    // The composer enabled, the focus in its field, named for Pilot.
    await expect(view.field).toBeFocused();
    await expect(view.field).toHaveAccessibleName('Message Pilot');
    await expect(view.box).not.toHaveClass(/\boff\b/);
    await view.field.pressSequentially('Pitch it by the lake.');
    await expect(view.send).toBeEnabled();
    expect(await kept(page)).toEqual({ 'chats/new': 'Pitch it by the lake.' });

    // Back is the chat it was opened from, and a row is a chat again.
    await page.goBack();
    expect(await hashOf(page)).toBe(`#chat/${chat.id}`);
    await expect(chatScreen.title).toHaveText(chat.title);

    // A pick again: the text typed for a new chat before cleared, the pick's line the environment and its folder.
    await list.newChat.click();
    await chatScreen.modal.env(env).click();
    await expect(chatScreen.modal.root).toHaveCount(0);
    expect(await hashOf(page)).toBe('#chat/new');
    await expect(chatScreen.lineEnv).toHaveText(`${env}-name`);
    await expect(chatScreen.lineFolder).toHaveText('Camp');
    await view.expectWords('');
    expect(await kept(page)).toEqual({});
    await expect(view.field).toBeFocused();
    await expect(view.field).toHaveAccessibleName('Message Claude');
  });

  test('the … menu offers the server\'s models and efforts, its defaults checked; the first Send makes the chat on the model and effort picked, the menu gone', { tag: '@wire' }, async ({
    people,
    chats,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn();
    await chats.stock();
    await chatScreen.open();
    const view = chatScreen.chat;
    await chatScreen.picker.pilot.click();
    const words = makeUnique('Plan the route.');
    await view.field.pressSequentially(words);

    await expect(view.runsOn).toHaveText('Opus · Extra');
    await view.menuButton.click();
    await expect(view.menu.locator('[aria-checked="true"]')).toHaveText(['OpusDefault', 'ExtraDefault']);
    await view.models.and(page.locator('[data-value="sonnet"]')).click();
    await view.efforts.and(page.locator('[data-value="high"]')).click();
    await expect(view.runsOn).toHaveText('Sonnet · High');
    await page.keyboard.press('Escape');

    // The first Send makes the chat on them: its foot the chat's own, and no menu.
    const started = view.acted('start');
    await view.send.click();
    const chatId = (await started).fields!.chat as string;
    expect(await standaloneChats.get(chatId)).toMatchObject({ kind: 'pilot', title: words, model: 'sonnet', reasoning_effort: 'high' });
    await expect.poll(() => hashOf(page)).toBe(`#chat/${chatId}`);
    await expect(view.runsOn).toHaveText('Sonnet · High');
    await expect(view.menuButton).toHaveCount(0);
    await expect(view.foot.locator('button')).toHaveCount(1);
  });
});

test.describe('Send on a new chat', () => {
  test("makes the chat: the message at the column's end from the press, the chat the list's first row, running, its title the message, its address in the new chat's entry; the cue the environment's start, then the session's, then the reply", { tag: ['@core', '@wire'] }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn({ name: 'Ada Example' });
    const env = await environment(controller, 'Camp');
    // The start lists the chat's folder before its create: the fake holds it while a file is in it.
    await controller.putFile(env, '/work/Camp/README.md', '# Invented\n');
    const other = await environment(controller, 'Other');
    const before = await standaloneChats.post({ kind: 'environment', environment_id: other, cwd: '/work/Missing', words: makeUnique('Which stove?') });
    await chatScreen.open();
    const list = chatScreen.list;
    const view = chatScreen.chat;
    await list.row(before.id).click();
    await list.newChat.click();
    const answered = startAnswer(page, env);
    await chatScreen.modal.env(env).click();
    await expect(chatScreen.lineFolder).toHaveText('Camp');
    // The pick's start, of an environment found running.
    expect(await answered).toMatchObject({ env_id: env, state: 'running' });

    // The environment stops meanwhile, its next start held, so that the cue shows it.
    await controller.setStatus(env, 'stopped');
    await controller.settleStarts(env, null);

    const words = makeUnique('Which tent do we take?');
    await view.field.pressSequentially(words);
    const shown = await view.watchMessages();
    // The server's answer is held on its way until the page has been read and typed in.
    const restore = await slowNetwork(page, 600_000);
    const asked = page.waitForRequest('**/api/projects/ui/chat');
    await view.field.press('Control+Enter');
    await asked;
    await expect(view.standInTexts).toHaveText([words]);
    await view.expectWords('');
    await expect(view.field).toBeFocused();
    await view.field.pressSequentially('And the pegs?');
    const started = view.acted('start');
    await restore();
    const chatId = (await started).fields!.chat as string;

    // Its address in the new chat's entry; the head its title over the environment; its row the list's first, running, selected.
    await expect.poll(() => hashOf(page)).toBe(`#chat/${chatId}`);
    await expect(chatScreen.title).toHaveText(words);
    await expect(chatScreen.lineEnv).toHaveText(`${env}-name`);
    await expect.poll(async () => (await list.ids())[0]).toBe(chatId);
    await expect(list.part(chatId, 'title')).toHaveText(words);
    await expect(list.part(chatId, 'mark')).toHaveAttribute('title', 'Running');
    await expect(list.selected()).toHaveAttribute('data-chat-id', chatId);
    // The message stood from the press through the switch, its record then in its place; what was typed since went with it, the focus too.
    await expect(view.standIns).toHaveCount(0);
    await expect(view.messageTexts).toHaveText([words]);
    expect((await shown()).filter(([messages]) => messages === 0)).toEqual([[0, 0]]);
    await view.expectWords('And the pegs?');
    await expect(view.field).toBeFocused();
    expect(await kept(page)).toEqual({ [`chats/${chatId}`]: 'And the pegs?' });

    // The cue: the environment's start, then the session's, then the reply streaming.
    await chatScreen.live(chatId);
    await expect(view.cue).toHaveText(`Starting ${env}-name`);
    await controller.setStatus(env, 'running');
    await expect(view.cue).toHaveText('Creating the session');
    const session = await working(controller, env);
    await controller.play(env, session, [blockStart(), delta('The dome ')]);
    await expect(view.phantom).toHaveText('The dome');
    await controller.play(env, session, [delta('is lighter.'), text('one', 'The dome is lighter.')]);
    await controller.finish(env, session, 'success', 'The dome is lighter.');
    await expect(view.texts).toHaveText(['The dome is lighter.']);
    await expect(view.replyEnds.getByTestId('chat.claude')).toHaveCount(1);

    // Back is the chat New chat was pressed over: the new chat's entry is the chat's.
    await page.goBack();
    expect(await hashOf(page)).toBe(`#chat/${before.id}`);
  });

  test('refused by the server, takes the message away and puts its words back over what was typed since, a toast in the API\'s words; nothing is made and the pick stays; a message refused in a chat that exists gives its words back too', { tag: '@wire' }, async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
    storeUpdate,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which stove?'));
    await controller.finish(chats.store, session, 'success', 'The gas one.');
    await chatScreen.open();
    const list = chatScreen.list;
    const view = chatScreen.chat;
    await chatScreen.picker.pilot.click();
    await expect(page.getByTestId('chats.list.rows')).toBeAttached();
    const rows = await list.ids();

    // While Pilot updates its store the server refuses a chat with Pilot. The refusal is held on its way until the page has been read and typed in.
    await storeUpdate.make();
    await view.field.pressSequentially('Which pan?');
    const restore = await slowNetwork(page, 600_000);
    await view.send.click();
    await expect(view.standInTexts).toHaveText(['Which pan?']);
    await view.expectWords('');
    await view.field.pressSequentially('And the lid?');
    const refused = view.refused('start');
    await restore();
    await refused;
    await toastHelper.expectErrorToast('Cannot send a message to Pilot because Pilot is updating');
    await expect(view.standIns).toHaveCount(0);
    await view.expectWords('Which pan?\nAnd the lid?');
    expect(await kept(page)).toEqual({ 'chats/new': 'Which pan?\nAnd the lid?' });

    // Nothing made: the address the new chat's, the pick under "New chat", the list as it was.
    expect(await hashOf(page)).toBe('#chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    expect(await list.ids()).toEqual(rows);

    // A message to the chat that exists, its words kept by the chat; the first refusal's toast is closed, so that the next is its own.
    await toastHelper.expectNoToast();
    await list.row(chat.id).click();
    await expect(view.messageTexts).toHaveText([chat.title]);
    await view.field.fill('And the lighter?');
    const again = await slowNetwork(page, 600_000);
    await view.send.click();
    await expect(view.standInTexts).toHaveText(['And the lighter?']);
    await view.expectWords('');
    expect((await kept(page))[`chats/${chat.id}`]).toBe('And the lighter?');
    await view.field.pressSequentially('And the fuel?');
    await again();
    await toastHelper.expectErrorToast('Cannot send a message to Pilot because Pilot is updating');
    await expect(view.standIns).toHaveCount(0);
    await expect(view.messageTexts).toHaveText([chat.title]);
    await view.expectWords('And the lighter?\nAnd the fuel?');
    expect((await kept(page))[`chats/${chat.id}`]).toBe('And the lighter?\nAnd the fuel?');
  });

  test("a pick the page form completes while New chat's modal stands lands as the modal closes, its start asked then; after that start fails, nothing of it shows; the Send starts the environment again, a failure then ending the turn with its reason, the chat made and stopped", { tag: '@wire' }, async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp', { name: `${env}-name`, status: 'stopped' });
    await controller.settleStarts(env, 'error', { severity: 'error', title: 'The pod cannot start', detail: 'Its image is missing' });
    await chatScreen.open();
    const view = chatScreen.chat;
    const asked = starts(page);

    // The pick completes while New chat's modal stands, its folders' read held until then: it waits, the modal open, and lands as the modal closes.
    await controller.holdFolders(env);
    await chatScreen.picker.env(env).click();
    await expect(chatScreen.picker.skeleton).toHaveCount(2);
    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    const landed = waitForUiState(page, 'env-picker.folders', 'ready');
    await controller.holdFolders(env, false);
    expect((await landed).metadata).toEqual({ env_id: env, outcome: 'picked' });
    await expect(chatScreen.modal.root).toBeVisible();
    await expect(chatScreen.line).toBeEmpty();
    expect(asked).toEqual([]);
    const answered = startAnswer(page, env);
    await chatScreen.modal.close.click();
    await expect(chatScreen.modal.root).toHaveCount(0);
    await answered;
    await expect.poll(() => controller.status(env)).toBe('error');

    // Its line and its composer as after any pick.
    await expect(chatScreen.lineEnv).toHaveText(`${env}-name`);
    await expect(chatScreen.lineFolder).toHaveText('Camp');
    await expect(chatScreen.picker.root).toHaveCount(0);
    await expect(view.box).not.toHaveClass(/\boff\b/);
    await expect(view.field).toBeFocused();
    await expect(view.send).toHaveAttribute('title', 'Send (Ctrl+Enter)');
    await expect(view.failures).toHaveCount(0);

    const words = makeUnique('Pitch the tent.');
    await view.field.pressSequentially(words);
    const started = view.acted('start');
    await view.send.click();
    const chatId = (await started).fields!.chat as string;
    await expect.poll(() => hashOf(page)).toBe(`#chat/${chatId}`);
    await expect(view.failures).toHaveText(['The pod cannot start']);
    await expect(view.replyEnds.last()).toContainText('· Failed');
    await expect(chatScreen.list.part(chatId, 'mark')).toHaveAttribute('title', 'Stopped');
    expect(asked).toEqual([env]);
  });
});
