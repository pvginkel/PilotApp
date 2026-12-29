/**
 * A chat whose environment is gone off a phone, on the real stack (F180.5, F176.10), its environment
 * removed from the fleet as KubeCoder deletes one: the bar comes over its composer at once, the chat
 * keeping its transcript, its row and head naming the environment it ran in. The bar's picker holds
 * the environments of the chat's repository alone; a pick of one, running or not, binds the chat at
 * once with no start, for everyone: the bar gone, the composer enabled with the focus, the row and the
 * head naming the environment picked with the chat's folder; the next message resumes the conversation
 * there, through the environment's start where it is stopped. The bar, the composer disabled whole and
 * the picker themselves are src/components/chats/gone-environment.browser.test.tsx's, which chats have
 * the bar src/hooks/use-open-chat.test.ts's, and a pick that misses the chat's folder, which the server
 * undoes, the backend suite's.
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
  const response = await request.get(`${backendUrl}/api/projects/ui/environments`);
  expect(response.status(), await response.text()).toBe(200);
  const fleet = (await response.json()) as { environments: { env_id: string; status: string }[] };
  return fleet.environments.find((environment) => environment.env_id === envId)?.status;
}

test.describe('A chat whose environment is gone', () => {
  test("has the bar over its composer, its row and head naming the environment it ran in; the bar's picker holds the chat's repository's environments alone; a pick of a stopped one binds the chat at once with no start, the composer enabled with the focus; the next message resumes the conversation there through its start", { tag: ['@core', '@wire'] }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    page,
    backendUrl,
  }) => {
    // A window tall enough that the modal, centred in the column, leaves the bar's button in view.
    await page.setViewportSize({ width: 1280, height: 1000 });
    await people.signIn();
    const repo = `example/${stem()}`;
    const ran = await environment(controller, repo);
    const stopped = await environment(controller, repo, { status: 'stopped' });
    await environment(controller, `example/${stem()}`);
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

    // KubeCoder deletes its environment: the bar over the composer, disabled; the transcript kept, the row and the head naming the environment it ran in.
    await controller.removeEnvironment(ran);
    await expect(chatScreen.goneLine).toHaveText(`${ran}-name, this chat's environment, is gone.`);
    await expect(view.box).toHaveClass(/\boff\b/);
    await expect(view.texts).toHaveText(['The dome.']);
    await expect(chatScreen.lineEnv).toHaveText(`${ran}-name`);
    await expect(list.part(chat.id, 'where')).toHaveAttribute('title', `${ran}-name · Camp`);
    await expect(list.part(chat.id, 'mark')).toHaveAttribute('title', 'Stopped');

    // Its picker, on the repository's environments alone; its button again closes it.
    const picker = chatScreen.gonePicker;
    await chatScreen.gonePick.click();
    await expect(picker.root).toBeVisible();
    await chatScreen.gonePick.click();
    await expect(picker.root).toHaveCount(0);
    await chatScreen.gonePick.click();
    await expect(picker.env(stopped)).toBeVisible();
    expect(await picker.ids()).toEqual([stopped]);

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

  test("bound by another person's pick, loses its bar here at once, the picker that stood with it, and names the environment picked; the bar back only where that environment goes in its turn", { tag: '@live' }, async ({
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
});
