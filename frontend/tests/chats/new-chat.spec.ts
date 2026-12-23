/**
 * A new chat up to its first Send off a phone (F179.1 to F179.3, F178.6), against the fake: New
 * chat over an open chat opens the picker as a modal over the column, its cross and Esc leaving
 * everything as it was, and a pick opens a new chat at `#chat/new`, a new entry, with nothing in
 * the column, no row selected, the text typed for a new chat before cleared and the focus in its
 * field. A new chat with nothing picked holds the page form and a composer disabled whole until a
 * pick; a reload forgets the pick and keeps the typed text. The `…` menu of the model and the
 * effort, from the server's offer. Send makes the chat on the pick, the model and the effort: the
 * message at the column's end from the press, the chat the list's first row, its address in the new
 * chat's entry, the environment's start in the cue, then the session's, then the reply; a Send the
 * server refuses makes nothing and puts the words back; a start that fails ends the turn with its
 * reason, the chat staying, stopped. The environment's start, which a folder's pick asks as it
 * lands, goes on in the background: a Send before it is up joins it, and one that failed shows
 * nothing before the Send, which starts the environment again. A pick the page form completes
 * while the modal stands waits, asking no start: the modal's pick replaces it, asking none for it,
 * and the modal closed but by a pick lets it land, its start asked then.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, and its fleet their
 * environments, so a spec names its chats and environments uniquely.
 */

import type { Locator, Page, Request } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { cssColour } from '../support/contrast';
import { makeUnique, waitForUiState } from '../support/helpers';
import { slowNetwork } from '../support/network';
import type { Controller } from '../support/controller';
import type { ChatScreenPage } from '../support/page-objects/chat-screen-page';
import { line, text } from '../chat/chat-tab/support';

const UNSENT_KEY = 'pilot.unsent';

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

/** The environments whose start the page asks from now on, in order. */
function starts(page: Page): string[] {
  const asked: string[] = [];
  page.on('request', (request: Request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() === 'POST' && /^\/api\/environments\/[^/]+\/start$/.test(path)) asked.push(path.split('/')[3]);
  });
  return asked;
}

/** The answer to the environment's start, once the page asks it. */
const startAnswer = (page: Page, id: string): Promise<{ env_id: string; state: string }> =>
  page
    .waitForResponse((response) => response.request().method() === 'POST' && new URL(response.url()).pathname === `/api/environments/${id}/start`)
    .then((response) => response.json() as Promise<{ env_id: string; state: string }>);

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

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
  test('over an open chat opens the modal, its cross and Esc leaving everything as it was; a pick opens a new chat at #chat/new, a new entry, the text typed for a new chat before cleared and the focus in its field', async ({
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

  test('a new chat with nothing picked holds the page form and a composer disabled whole until a pick, which puts its line under "New chat" and the focus in the field; a reload forgets the pick and keeps the typed text', async ({
    people,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await chatScreen.open();
    const view = chatScreen.chat;

    // The page form with no cross; the composer at the foot disabled whole, on the muted tint.
    await expect(chatScreen.picker.root).toBeVisible();
    await expect(chatScreen.picker.close).toHaveCount(0);
    await expect(chatScreen.line).toBeEmpty();
    await expect(view.box).toHaveClass(/\boff\b/);
    await expect(view.box).toHaveAttribute('aria-disabled', 'true');
    await expect(view.box).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--muted))'));
    await expect(view.hint).toHaveCSS('opacity', '0.55');
    await expect(view.runsOn).toHaveText('Opus · Extra');
    await expect(view.runsOn).toHaveCSS('opacity', '0.55');
    await expect(view.send).toBeDisabled();
    await expect(view.send).toHaveAttribute('title', 'Pick an environment first');
    await expect(view.menuButton).toBeDisabled();
    // The field takes no text and no focus.
    await expect(view.field).toHaveAttribute('contenteditable', 'false');
    await expect(view.field).toHaveAttribute('aria-disabled', 'true');
    await view.field.click({ force: true });
    await expect(view.field).not.toBeFocused();
    await page.keyboard.type('Lost');
    await view.expectWords('');

    // A pick on the page form: the picker gone, its line under "New chat", the composer enabled, the focus in the field.
    await chatScreen.picker.pilot.click();
    await expect(chatScreen.picker.root).toHaveCount(0);
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await expect(view.field).toBeFocused();
    await expect(view.box).not.toHaveClass(/\boff\b/);
    await expect(view.box).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--background))'));
    await expect(view.hint).toHaveCSS('opacity', '1');
    await expect(view.menuButton).toBeEnabled();
    await expect(view.send).toHaveAttribute('title', 'Send (Ctrl+Enter)');
    await view.field.pressSequentially('Where do we camp?');
    await expect(view.send).toBeEnabled();

    // A reload: nothing picked, the typed text kept in the field it cannot send from.
    await page.reload();
    await expect(chatScreen.picker.root).toBeVisible();
    await expect(chatScreen.line).toBeEmpty();
    await view.expectWords('Where do we camp?');
    await expect(view.box).toHaveClass(/\boff\b/);
    await expect(view.send).toBeDisabled();
  });

  test('the … menu at the foot\'s left offers the model and the effort, a check on the chosen one and "Default" by the server\'s; a pick keeps it open, a press outside or Esc closes it; the first Send makes the chat on them and the menu goes', async ({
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
    await expect(view.field).toBeFocused();

    // At the foot's left, before the model and effort and Send.
    await expect(view.foot.locator(':scope > *')).toHaveCount(3);
    expect((await box(view.menuButton)).x).toBeLessThan((await box(view.runsOn)).x);
    await expect(view.menuButton).toHaveAttribute('title', 'More');
    await expect(view.menuButton).toHaveAccessibleName('The chat’s menu');
    await expect(view.runsOn).toHaveText('Opus · Extra');

    // Opening upward over the chat, 6 px over the box, flush with its left edge.
    await view.menuButton.click();
    await expect(view.menu).toBeVisible();
    await expect(view.menuButton).toHaveAttribute('aria-expanded', 'true');
    const [menu, frame] = [await box(view.menu), await box(view.box)];
    expect(Math.abs(menu.x - frame.x)).toBeLessThan(1);
    expect(Math.abs(menu.y + menu.height - (frame.y - 6))).toBeLessThan(1);

    // Model and Effort, a check on the server's default, "Default" beside it, and no Start new chat.
    await expect(view.models.locator('.grow')).toHaveText(['Sonnet', 'Opus', 'Fable']);
    await expect(view.efforts.locator('.grow')).toHaveText(['Low', 'Medium', 'High', 'Extra', 'Max']);
    await expect(view.menu.locator('[aria-checked="true"]')).toHaveText(['OpusDefault', 'ExtraDefault']);
    await expect(view.menu.locator('.pick-default')).toHaveCount(2);
    await expect(view.menu.getByRole('menuitemradio')).toHaveCount(8);
    await expect(view.menu.getByRole('menuitem')).toHaveCount(0);

    // A pick keeps it open; the check moves, "Default" stays by the server's, the foot shows the pick.
    await view.models.and(page.locator('[data-value="sonnet"]')).click();
    await expect(view.menu).toBeVisible();
    await expect(view.menu.locator('[aria-checked="true"]')).toHaveText(['Sonnet', 'ExtraDefault']);
    await expect(view.runsOn).toHaveText('Sonnet · Extra');
    await view.efforts.and(page.locator('[data-value="high"]')).click();
    await expect(view.menu.locator('[aria-checked="true"]')).toHaveText(['Sonnet', 'High']);
    await expect(view.runsOn).toHaveText('Sonnet · High');

    // Esc closes it, the focus back in the field; a press outside it closes it too.
    await page.keyboard.press('Escape');
    await expect(view.menu).toHaveCount(0);
    await expect(view.field).toBeFocused();
    await view.menuButton.click();
    await expect(view.menu).toBeVisible();
    await chatScreen.title.click();
    await expect(view.menu).toHaveCount(0);
    await expect(view.runsOn).toHaveText('Sonnet · High');

    // The first Send makes the chat on them: its foot the chat's own, and no menu.
    const words = makeUnique('Plan the route.');
    await view.field.click();
    await view.field.pressSequentially(words);
    const started = view.acted('start');
    await view.send.click();
    const chatId = (await started).fields!.chat as string;
    expect(await standaloneChats.get(chatId)).toMatchObject({ kind: 'pilot', model: 'sonnet', reasoning_effort: 'high' });
    await expect.poll(() => hashOf(page)).toBe(`#chat/${chatId}`);
    await expect(view.runsOn).toHaveText('Sonnet · High');
    await expect(view.menuButton).toHaveCount(0);
    await expect(view.foot.locator('button')).toHaveCount(1);
  });
});

test.describe('Send on a new chat', () => {
  test("makes the chat: the message at the column's end from the press, the chat the list's first row, running, its title the message, its address in the new chat's entry; the cue the environment's start, then the session's, then the reply", { tag: '@core' }, async ({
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
    const started = view.acted('start');
    const restore = await slowNetwork(page, 1_000);
    await view.field.press('Control+Enter');
    await expect(view.standInTexts).toHaveText([words]);
    await view.expectWords('');
    await expect(view.field).toBeFocused();
    await view.field.pressSequentially('And the pegs?');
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

  test('refused by the server, takes the message away and puts its words back over what was typed since, a toast in the API\'s words; nothing is made and the pick stays', async ({
    people,
    chatScreen,
    storeUpdate,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    await chatScreen.open();
    const list = chatScreen.list;
    const view = chatScreen.chat;
    await chatScreen.picker.pilot.click();
    await expect(page.getByTestId('chats.list.rows')).toBeAttached();
    const rows = await list.ids();

    // While Pilot updates its store the server refuses a chat with Pilot, a second after the Send.
    await storeUpdate.make();
    await view.field.pressSequentially('Which pan?');
    const refused = view.refused('start');
    const restore = await slowNetwork(page, 1_000);
    await view.send.click();
    await expect(view.standInTexts).toHaveText(['Which pan?']);
    await view.expectWords('');
    await view.field.pressSequentially('And the lid?');
    await refused;
    await restore();
    await toastHelper.expectErrorToast('Cannot send a message to Pilot because Pilot is updating');
    await expect(view.standIns).toHaveCount(0);
    await view.expectWords('Which pan?\nAnd the lid?');
    expect(await kept(page)).toEqual({ 'chats/new': 'Which pan?\nAnd the lid?' });

    // Nothing made: the address the new chat's, the pick under "New chat", the list as it was.
    expect(await hashOf(page)).toBe('#chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    expect(await list.ids()).toEqual(rows);
  });

  test('whose start fails ends the turn with its reason, the chat staying, stopped', async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    // No file in the folder: the fake holds no such folder, and the start's listing of it fails.
    const env = await environment(controller, 'Missing');
    await chatScreen.open();
    const view = chatScreen.chat;
    await chatScreen.picker.env(env).click();
    await expect(chatScreen.lineFolder).toHaveText('Missing');

    const words = makeUnique('Pitch the tent.');
    await view.field.pressSequentially(words);
    const started = view.acted('start');
    await view.send.click();
    const chatId = (await started).fields!.chat as string;
    await expect.poll(() => hashOf(page)).toBe(`#chat/${chatId}`);
    await expect(view.failures).toHaveText(["no such file or directory: '/work/Missing'"]);
    await expect(view.replyEnds.last()).toContainText('· Failed');
    await expect(chatScreen.list.part(chatId, 'mark')).toHaveAttribute('title', 'Stopped');
    await expect(view.send).toBeVisible();
  });

  test("before the environment the folder's pick started is up joins that start: the cue the environment's start, the turn going on once it runs", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp', { name: `${env}-name`, status: 'stopped' });
    await controller.settleStarts(env, null);
    await controller.putFile(env, '/work/Camp/README.md', '# Invented\n');
    await chatScreen.open();
    const view = chatScreen.chat;
    const asked = starts(page);

    // The one folder taken at once: the pick's start accepted, the environment coming up.
    const answered = startAnswer(page, env);
    await chatScreen.picker.env(env).click();
    await expect(chatScreen.lineFolder).toHaveText('Camp');
    expect(await answered).toMatchObject({ env_id: env, state: 'accepted' });
    await expect(view.send).toHaveAttribute('title', 'Send (Ctrl+Enter)');
    expect(await controller.status(env)).toBe('starting');

    const words = makeUnique('Which stove?');
    await view.field.pressSequentially(words);
    const started = view.acted('start');
    await view.send.click();
    const chatId = (await started).fields!.chat as string;
    await chatScreen.live(chatId);
    await expect(view.cue).toHaveText(`Starting ${env}-name`);
    await controller.setStatus(env, 'running');
    await expect(view.cue).toHaveText('Creating the session');
    const session = await working(controller, env);
    await controller.play(env, session, [text('one', 'The gas one.')]);
    await controller.finish(env, session, 'success', 'The gas one.');
    await expect(view.texts).toHaveText(['The gas one.']);
    expect(asked).toEqual([env]);
  });

  test("after a start the folder's pick began fails, shows nothing of it; the Send starts the environment again, a failure then ending the turn with its reason, the chat made and stopped", async ({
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

    const answered = startAnswer(page, env);
    await chatScreen.picker.env(env).click();
    await answered;
    await expect.poll(() => controller.status(env)).toBe('error');

    // Its line and its composer as after any pick.
    await expect(chatScreen.lineEnv).toHaveText(`${env}-name`);
    await expect(chatScreen.lineFolder).toHaveText('Camp');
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

test.describe("A pick the page form completes while New chat's modal stands", () => {
  /** A stopped environment's pick on the page form, its folder read held: the folder screen waits on it. */
  async function waitingPick(controller: Controller, chatScreen: ChatScreenPage, name: string): Promise<string> {
    const id = stem();
    await controller.addEnvironment(id, `example/${name}`, { name: `${id}-name`, status: 'stopped' });
    await controller.holdFolders(id);
    await chatScreen.picker.env(id).click();
    await expect(chatScreen.picker.skeleton).toHaveCount(2);
    return id;
  }

  /** The page form's held pick completed while the modal stands: its read released and the one folder taken. */
  async function completedUnderTheModal(controller: Controller, chatScreen: ChatScreenPage, page: Page, env: string): Promise<void> {
    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    const landed = waitForUiState(page, 'env-picker.folders', 'ready');
    await controller.holdFolders(env, false);
    expect((await landed).metadata).toEqual({ env_id: env, outcome: 'picked' });
    await expect(chatScreen.modal.root).toBeVisible();
    await expect(chatScreen.line).toBeEmpty();
  }

  test("neither closes the modal, lands under \"New chat\" nor starts; the modal's pick of Pilot replaces it, asking no start", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await chatScreen.open();
    const asked = starts(page);
    const env = await waitingPick(controller, chatScreen, 'Held');
    await completedUnderTheModal(controller, chatScreen, page, env);

    // The later act wins.
    await chatScreen.modal.pilot.click();
    await expect(chatScreen.modal.root).toHaveCount(0);
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await expect(chatScreen.lineEnv).toHaveCount(0);
    await expect(chatScreen.picker.root).toHaveCount(0);
    await expect(chatScreen.chat.field).toBeFocused();

    // A later pick of an environment asks its own start, and the only one.
    const other = await environment(controller, 'Later');
    await chatScreen.list.newChat.click();
    const answered = startAnswer(page, other);
    await chatScreen.modal.env(other).click();
    await answered;
    await expect(chatScreen.lineFolder).toHaveText('Later');
    expect(asked).toEqual([other]);
    expect(await controller.status(env)).toBe('stopped');
  });

  test("the modal's pick of another environment replaces it, asking that one's start alone", async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();
    const asked = starts(page);
    const env = await waitingPick(controller, chatScreen, 'Held');
    const other = await environment(controller, 'Taken');
    await completedUnderTheModal(controller, chatScreen, page, env);

    const answered = startAnswer(page, other);
    await chatScreen.modal.env(other).click();
    await answered;
    await expect(chatScreen.modal.root).toHaveCount(0);
    await expect(chatScreen.lineEnv).toHaveText(`${other}-name`);
    await expect(chatScreen.lineFolder).toHaveText('Taken');
    expect(asked).toEqual([other]);
    expect(await controller.status(env)).toBe('stopped');
  });

  for (const by of ['its cross', 'Esc'] as const) {
    test(`lands under "New chat" as the modal closes by ${by}, as it would have with no modal open, its start asked then`, async ({
      people,
      controller,
      chatScreen,
      page,
    }) => {
      await people.signIn();
      await chatScreen.open();
      const asked = starts(page);
      const env = await waitingPick(controller, chatScreen, 'Kept');
      await completedUnderTheModal(controller, chatScreen, page, env);

      const answered = startAnswer(page, env);
      if (by === 'Esc') await page.keyboard.press('Escape');
      else await chatScreen.modal.close.click();
      await expect(chatScreen.modal.root).toHaveCount(0);
      await expect(chatScreen.lineEnv).toHaveText(`${env}-name`);
      await expect(chatScreen.lineFolder).toHaveText('Kept');
      await expect(chatScreen.picker.root).toHaveCount(0);
      await expect(chatScreen.chat.field).toBeFocused();
      expect(await answered).toMatchObject({ env_id: env });
      expect(asked).toEqual([env]);
    });
  }
});
