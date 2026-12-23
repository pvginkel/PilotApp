/**
 * A chat whose environment is gone off a phone (F180.5, F176.10), against the fake, its environment
 * removed from the fleet as KubeCoder deletes one: the chat keeps its transcript, its row and head
 * naming the environment it ran in, and over its composer stands the bar, "Pick an environment" and
 * "<name>, this chat's environment, is gone.", the composer disabled whole meanwhile. The bar's
 * button opens the picker as the modal over the column on the chat's repository's environments
 * alone, yours of it and the managed ones of it, with no Pilot row and no folder screen; "No
 * environment of <owner/Name>" where the repository has none left. A pick of one, running or not,
 * binds the chat at once with no start, for everyone: the bar gone, the composer enabled with the
 * focus, the row and the head naming the environment picked with the chat's folder; the next message
 * resumes the conversation there, through the environment's start where it is stopped. Where the
 * environment picked has no such folder, that message's turn fails with KubeCoder's reason and the
 * chat is back on its gone environment, its bar asking again. A stopped environment is not gone, and
 * a Pilot chat never has the bar.
 *
 * The worker's backend holds every chat its earlier specs made, and its fleet their environments, so
 * a spec names its environments and their repositories uniquely.
 */

import type { APIRequestContext } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { Controller } from '../support/controller';
import { text } from '../chat/chat-tab/support';

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

/** An environment of the repository's named `<id>-name`, running unless `status` says otherwise, of yours unless `managedBy` names its client; its id. */
async function environment(controller: Controller, repo: string, { status = 'running', managedBy = null }: { status?: 'running' | 'stopped'; managedBy?: string | null } = {}): Promise<string> {
  const id = stem();
  await controller.addEnvironment(id, repo, { name: `${id}-name`, status, managedBy });
  return id;
}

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

/** The environment's status as Pilot's server reads the fleet. */
async function statusOf(request: APIRequestContext, backendUrl: string, envId: string): Promise<string | undefined> {
  const response = await request.get(`${backendUrl}/api/environments`);
  expect(response.status(), await response.text()).toBe(200);
  const fleet = (await response.json()) as { environments: { env_id: string; status: string }[] };
  return fleet.environments.find((environment) => environment.env_id === envId)?.status;
}

test.describe('A chat whose environment is gone', () => {
  test("has the bar over a composer disabled whole, its row and head naming the environment it ran in; the bar's picker holds the chat's repository's environments alone; a pick of a stopped one binds the chat at once with no start, the composer enabled with the focus; the next message resumes the conversation there through its start", { tag: '@core' }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    page,
    backendUrl,
  }) => {
    await people.signIn();
    const repo = `example/${stem()}`;
    const ran = await environment(controller, repo);
    const stopped = await environment(controller, repo, { status: 'stopped' });
    const managed = await environment(controller, repo, { managedBy: 'pilot' });
    const elsewhere = await environment(controller, `example/${stem()}`);
    const { chat, session } = await standaloneChats.inEnvironment(ran, '/work/Camp', makeUnique('Which tent?'));
    // A line played gives the chat its conversation, which a later run resumes.
    await controller.play(ran, session, [text('dome', 'The dome.')]);
    await controller.finish(ran, session, 'success', 'The dome.');
    await chatScreen.open();
    const list = chatScreen.list;
    const view = chatScreen.chat;
    const live = chatScreen.live(chat.id);
    await list.row(chat.id).click();
    await live;
    await expect(view.replyEnds).toHaveCount(1);
    await expect(chatScreen.gone).toHaveCount(0);

    // KubeCoder deletes its environment: the bar over the composer, the composer disabled whole; the transcript kept, the row and the head naming the environment it ran in.
    await controller.removeEnvironment(ran);
    await expect(chatScreen.goneLine).toHaveText(`${ran}-name, this chat's environment, is gone.`);
    await expect(chatScreen.gonePick).toHaveText('Pick an environment');
    await expect(chatScreen.gonePick).toHaveClass(/\bbtn-primary\b/);
    await expect(view.box).toHaveClass(/\boff\b/);
    await expect(view.box).toHaveAttribute('aria-disabled', 'true');
    await expect(view.send).toBeDisabled();
    await expect(view.send).toHaveAttribute('title', 'Pick an environment first');
    await expect(view.field).toHaveAttribute('contenteditable', 'false');
    await expect(view.texts).toHaveText(['The dome.']);
    await expect(chatScreen.lineEnv).toHaveText(`${ran}-name`);
    await expect(list.part(chat.id, 'where')).toHaveAttribute('title', `${ran}-name · Camp`);
    // The bar stands over the box, in the column.
    const [bar, box] = [(await chatScreen.gone.boundingBox())!, (await view.box.boundingBox())!];
    expect(bar.y + bar.height).toBeLessThanOrEqual(box.y);
    await expect(list.part(chat.id, 'mark')).toHaveAttribute('title', 'Stopped');

    // Its picker: the modal over the column, the repository's environments alone, yours of it, the managed ones of it behind the swap row; no Pilot row.
    const picker = chatScreen.gonePicker;
    await chatScreen.gonePick.click();
    await expect(picker.root).toBeVisible();
    await expect(chatScreen.gonePick).toHaveAttribute('aria-expanded', 'true');
    await expect(picker.find).toBeFocused();
    expect(await picker.ids()).toEqual([stopped]);
    await expect(picker.pilot).toHaveCount(0);
    await expect(picker.managedCount).toHaveText('1');
    await picker.managed.click();
    expect(await picker.ids()).toEqual([managed]);
    await picker.back.click();
    // The find matches within those environments.
    await picker.find.fill(`${elsewhere}-name`);
    await expect(picker.none).toHaveText(`No environment matches “${elsewhere}-name”`);
    await picker.find.fill('-name');
    await expect.poll(() => picker.ids()).toEqual([stopped, managed]);
    await picker.find.fill('');

    // A pick of the stopped one: taken at once, no folder screen and no start; the chat bound, for everyone.
    await controller.settleStarts(stopped, null);
    const bound = view.acted('bind');
    await picker.env(stopped).click();
    await expect(picker.root).toHaveCount(0);
    await bound;
    await expect(chatScreen.gone).toHaveCount(0);
    await expect(view.box).not.toHaveClass(/\boff\b/);
    await expect(view.field).toBeFocused();
    await expect(chatScreen.lineEnv).toHaveText(`${stopped}-name`);
    await expect(chatScreen.lineFolder).toHaveText('Camp');
    await expect(list.part(chat.id, 'where')).toHaveAttribute('title', `${stopped}-name · Camp`);
    expect(await statusOf(page.request, backendUrl, stopped)).toBe('stopped');
    expect((await standaloneChats.get(chat.id)).environment).toMatchObject({ id: stopped, gone: false });

    // The next message resumes the conversation there, through the environment's start.
    await controller.putFile(stopped, '/work/Camp/README.md', '# Invented\n');
    await view.field.pressSequentially('And the pegs?');
    const sent = view.acted('send');
    await view.field.press('Control+Enter');
    await sent;
    await expect(view.cue).toHaveText(`Starting ${stopped}-name`);
    await controller.setStatus(stopped, 'running');
    const resumed = await working(controller, stopped);
    const { runs } = await standaloneChats.records(chat.id);
    expect(runs.map((run) => run.resumes)).toEqual([false, true]);
    await expect(view.root.getByTestId('chat.resumed')).toHaveCount(1);
    await controller.play(stopped, resumed, [text('pegs', 'Twelve pegs.')]);
    await controller.finish(stopped, resumed, 'success', 'Twelve pegs.');
    await expect(view.messageTexts).toHaveText([chat.title, 'And the pegs?']);
    await expect(view.texts).toHaveText(['The dome.', 'Twelve pegs.']);
    await expect(chatScreen.gone).toHaveCount(0);
  });

  test("bound by another person's pick, loses its bar here at once, the picker that stood with it, and names the environment picked; the bar back only where that environment goes in its turn", async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn({ name: 'Ada Example' });
    const bea = await chats.other('Bea Example', makeUnique('bea', 8));
    const repo = `example/${stem()}`;
    const ran = await environment(controller, repo);
    const picked = await environment(controller, repo);
    const { chat, session } = await standaloneChats.inEnvironment(ran, '/work/Camp', makeUnique('Which stove?'));
    await controller.finish(ran, session, 'success', 'The small one.');
    await chatScreen.open();
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    await controller.removeEnvironment(ran);
    await expect(chatScreen.gone).toBeVisible();
    await expect(chatScreen.list.part(chat.id, 'mark')).toHaveAttribute('title', 'Stopped');
    await chatScreen.gonePick.click();
    await expect(chatScreen.gonePicker.root).toBeVisible();

    await bea.bindChat(chat.id, picked);
    await expect(chatScreen.gone).toHaveCount(0);
    await expect(chatScreen.gonePicker.root).toHaveCount(0);
    await expect(chatScreen.chat.box).not.toHaveClass(/\boff\b/);
    await expect(chatScreen.lineEnv).toHaveText(`${picked}-name`);
    await expect(chatScreen.list.part(chat.id, 'where')).toHaveAttribute('title', `${picked}-name · Camp`);

    // The environment picked goes in its turn: the bar back, naming it, and no picker opened by itself.
    await controller.removeEnvironment(picked);
    await expect(chatScreen.goneLine).toHaveText(`${picked}-name, this chat's environment, is gone.`);
    await expect(chatScreen.gonePick).toHaveAttribute('aria-expanded', 'false');
    await expect(chatScreen.gonePicker.root).toHaveCount(0);
  });

  test("where the environment picked has no such folder, the message's turn fails with that reason and the chat is back on its gone environment, its bar asking again", async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    const repo = `example/${stem()}`;
    const ran = await environment(controller, repo);
    // No file in the chat's folder there: the fake holds no such folder.
    const bare = await environment(controller, repo);
    const { chat, session } = await standaloneChats.inEnvironment(ran, '/work/Camp', makeUnique('Where is the map?'));
    await controller.finish(ran, session, 'success', 'In the car.');
    await chatScreen.open();
    const view = chatScreen.chat;
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    await controller.removeEnvironment(ran);
    await expect(chatScreen.list.part(chat.id, 'mark')).toHaveAttribute('title', 'Stopped');
    await chatScreen.gonePick.click();
    const bound = view.acted('bind');
    await chatScreen.gonePicker.env(bare).click();
    await bound;
    await expect(chatScreen.lineEnv).toHaveText(`${bare}-name`);

    await view.field.pressSequentially('Still there?');
    await view.field.press('Control+Enter');
    await expect(view.failures).toHaveText(["no such file or directory: '/work/Camp'"]);
    await expect(view.replyEnds.last()).toContainText('· Failed');
    await expect(chatScreen.goneLine).toHaveText(`${ran}-name, this chat's environment, is gone.`);
    await expect(view.box).toHaveClass(/\boff\b/);
    await expect(chatScreen.lineEnv).toHaveText(`${ran}-name`);
    await expect(chatScreen.list.part(chat.id, 'where')).toHaveAttribute('title', `${ran}-name · Camp`);
  });
});

test.describe('The picker of a chat whose environment is gone', () => {
  test('says "No environment of <owner/Name>" where the repository has none left; Esc and the cross change nothing, the focus back on its button; its button again closes it; it and New chat\'s modal stand one at a time', async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    // A window tall enough that the modal, centred in the column, leaves the bar's button in view.
    await page.setViewportSize({ width: 1280, height: 1000 });
    await people.signIn();
    const repo = `example/${stem()}`;
    const ran = await environment(controller, repo);
    const { chat, session } = await standaloneChats.inEnvironment(ran, '/work/Camp', makeUnique('Who has the lantern?'));
    await controller.finish(ran, session, 'success', 'Bea has it.');
    await chatScreen.open();
    const live = chatScreen.live(chat.id);
    await chatScreen.list.row(chat.id).click();
    await live;
    await controller.removeEnvironment(ran);
    const picker = chatScreen.gonePicker;

    // The repository has none left: one muted line, and no swap row.
    await chatScreen.gonePick.click();
    await expect(picker.none).toHaveText(`No environment of ${repo}`);
    await expect(picker.rows).toHaveCount(0);
    await expect(picker.managed).toHaveCount(0);

    // Esc closes it, the focus back on its button, the bar as it was.
    await picker.find.press('Escape');
    await expect(picker.root).toHaveCount(0);
    await expect(chatScreen.gonePick).toBeFocused();
    await expect(chatScreen.gonePick).toHaveAttribute('aria-expanded', 'false');
    await expect(chatScreen.gone).toBeVisible();

    // Its button again closes it; so does its cross.
    await chatScreen.gonePick.click();
    await expect(picker.root).toBeVisible();
    await chatScreen.gonePick.click();
    await expect(picker.root).toHaveCount(0);
    await chatScreen.gonePick.click();
    await picker.close.click();
    await expect(picker.root).toHaveCount(0);
    await expect(chatScreen.gone).toBeVisible();

    // One modal at a time: New chat's closes it, and its button closes New chat's.
    await chatScreen.gonePick.click();
    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    await expect(picker.root).toHaveCount(0);
    await chatScreen.gonePick.click();
    await expect(picker.root).toBeVisible();
    await expect(chatScreen.modal.root).toHaveCount(0);
  });

  test('stands for neither a chat whose environment stopped nor a chat with Pilot', async ({ people, controller, chats, chatScreen, standaloneChats }) => {
    await people.signIn();
    const env = await environment(controller, `example/${stem()}`);
    const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Is the fire out?'));
    await controller.finish(env, session, 'success', 'It is.');
    const pilot = await standaloneChats.pilot(makeUnique('What is open?'));
    await controller.finish(chats.store, pilot.session, 'success', 'Nothing.');
    await chatScreen.open();
    const view = chatScreen.chat;

    // A stopped environment is not gone: the chat stops, and takes a message.
    await controller.setStatus(env, 'stopped');
    await chatScreen.list.row(chat.id).click();
    await expect(chatScreen.list.part(chat.id, 'mark')).toHaveAttribute('title', 'Stopped');
    await expect(view.replyEnds).toHaveCount(1);
    await expect(chatScreen.gone).toHaveCount(0);
    await expect(view.box).not.toHaveClass(/\boff\b/);

    // A chat with Pilot never has it.
    await chatScreen.list.row(pilot.chat.id).click();
    await expect(view.replyEnds).toHaveCount(1);
    await expect(chatScreen.gone).toHaveCount(0);
    await expect(view.box).not.toHaveClass(/\boff\b/);
  });
});
