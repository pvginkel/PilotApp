/**
 * Pilot's warnings in the Environments popup's questions (F177.9, F177.13), on a new chat's page,
 * said before KubeCoder's text and read from Pilot's record as the question opens: on an
 * environment where a work item's turn is running or starting, Stop, Kill, Restart, Reset and
 * Delete ask first, a line per work item, Stop's adding that it breaks the run; on one a work item
 * is bound to between its turns, Reset and Delete add its line, and Stop, Kill and Restart ask as
 * KubeCoder's do, Stop asking nothing; on the store, the five ask with the store's line.
 *
 * A work item's environment is one of Pilot's pool, managed by Pilot, on the hidden list while it is
 * clean. The store is the worker's, where its chats run, of yours: a spec that moves it puts it back
 * running.
 */

import type { Page, Request } from '@playwright/test';
import { askOf } from '../support/ask';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import type { EnvPopupPage } from '../support/page-objects/chat-screen-page';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';

const TITLE = 'Moving the shed sensors';
const TEXTS = {
  kill: "The pod is force-removed at zero grace to recover a stuck environment. The environment's storage, its address and its DNS name are kept, and it can be started again.",
  restart:
    'The pod is recreated against the on-disk configuration, so running sessions and tool-container state go with it. A configuration the controller refuses is reported without touching the running environment.',
  reset:
    "This wipes the environment's storage — /work, the persistent home folders and the services' data — then rebuilds it from the repository's manifest and brings it back up. The environment keeps its id, its address and its DNS name.",
  delete: "This removes the pod, the environment's storage, its load-balancer address and its .home DNS name. The shared home folder is kept.",
};
const BREAKS = 'Stopping it breaks that run.';
const STORE_LINE = "This is the environment Pilot's brain runs in. While it is down, Pilot answers no chat and runs no work.";

const running = (name: string) => `${name} is running the work item “${TITLE}”.`;
const holds = (name: string) => `${name} holds the work item “${TITLE}”; its next turn resumes there.`;

/** A work item started in a project of the signed-in person's, once its session reads `state`: its id and its environment's. */
async function startWork({ people, projects }: { people: People; projects: Projects }, state: 'running' | 'starting') {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Warned'), members: [me.handle!] });
  const work = await projects.startWork(project, { title: TITLE, brief: 'Move the sensors.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe(state);
  const { id } = await projects.environment(project, work);
  return { project, work, envId: id };
}

/** The writes the page sends on the environment, from now on: "<method> <path>". */
function writes(page: Page, id: string): string[] {
  const sent: string[] = [];
  page.on('request', (request: Request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() !== 'GET' && (path === `/api/environments/${id}` || path.startsWith(`/api/environments/${id}/`))) sent.push(`${request.method()} ${path}`);
  });
  return sent;
}

/** The reads of Pilot's warnings on the environment the page sends, from now on. */
function warningReads(page: Page, id: string): Request[] {
  const read: Request[] = [];
  page.on('request', (request: Request) => {
    if (request.method() === 'GET' && new URL(request.url()).pathname === `/api/environments/${id}/warnings`) read.push(request);
  });
  return read;
}

/** The form event of the popup's act `verb` on the environment, `success` or `error`. */
const formEvent = (page: Page, verb: string, id: string, phase: 'success' | 'error') =>
  waitTestEvent<{ formId: string; phase: string; fields?: { env?: string } }>(
    page,
    'form',
    (event) => event.formId === `envs.${verb}` && event.phase === phase && event.fields?.env === id,
  );

/** The popup's row of the environment, the hidden list shown where it stands there: its label. */
async function shown(popup: EnvPopupPage, id: string, hidden: boolean): Promise<string> {
  if (hidden) await popup.swap.click();
  await expect(popup.env(id)).toBeVisible();
  return (await popup.env(id).getByTestId('chats.envs.popup.env.name').textContent())!;
}

/** Opens the question of the row's button `verb`, Stop or Kill. */
async function pressButton(popup: EnvPopupPage, id: string, verb: 'stop' | 'kill') {
  await popup.env(id).hover();
  await popup.button(id, verb).click();
}

/** Opens the question of the row's menu's `verb`, Restart, Reset or Delete. */
async function pressMenu(popup: EnvPopupPage, id: string, verb: 'restart' | 'reset' | 'delete') {
  await popup.env(id).hover();
  await popup.more(id).click();
  await popup.menuItem(verb).click();
}

const ASKS = {
  stop: 'chats.envs.popup.env.stop.ask',
  kill: 'chats.envs.popup.env.kill.ask',
  restart: 'chats.envs.popup.env.menu.restart.ask',
  reset: 'chats.envs.popup.env.menu.reset.ask',
  delete: 'chats.envs.popup.env.menu.delete.ask',
};

/** The question of `verb` stands with `lines` under "<Verb> <name>?"; Cancel drops it. */
async function expectAsked(page: Page, verb: keyof typeof ASKS, name: string, lines: string[]) {
  const word = verb[0].toUpperCase() + verb.slice(1);
  const ask = askOf(page, ASKS[verb]);
  await expect(ask.head).toHaveText(`${word} ${name}?`);
  await expect(ask.lines).toHaveText(lines);
  await expect(ask.yes).toHaveText(word);
  await expect(ask.yes).toHaveClass(/\bbtn-danger\b/);
  await expect(ask.cancel).toBeFocused();
  await ask.cancel.click();
  await expect(ask.root).toHaveCount(0);
}

test.describe("Pilot's warnings in the popup's questions", () => {
  test("a work item's turn running there: Stop, Restart and Delete ask first, its line before KubeCoder's text, Stop's adding that it breaks the run; Stop's act stops it", async ({
    people,
    projects,
    chatScreen,
    page,
  }) => {
    const { envId } = await startWork({ people, projects }, 'running');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const name = await shown(popup, envId, true);
    const sent = writes(page, envId);

    await pressButton(popup, envId, 'stop');
    const stop = askOf(page, ASKS.stop);
    await expect(stop.root).toHaveAttribute('role', 'dialog');
    await expect(stop.yes).toHaveAttribute('title', `Stop ${name}`);
    await expect(popup.button(envId, 'stop')).toHaveClass(/\basking\b/);
    await expectAsked(page, 'stop', name, [running(name), BREAKS]);
    await expect(popup.button(envId, 'stop')).toBeFocused();

    await pressMenu(popup, envId, 'restart');
    await expectAsked(page, 'restart', name, [running(name), TEXTS.restart]);
    await pressMenu(popup, envId, 'delete');
    await expectAsked(page, 'delete', name, [running(name), TEXTS.delete]);
    expect(sent).toEqual([]);

    await pressButton(popup, envId, 'stop');
    await expect(stop.lines).toHaveText([running(name), BREAKS]);
    const stopped = formEvent(page, 'stop', envId, 'success');
    await stop.yes.click();
    await stopped;
    await expect(stop.root).toHaveCount(0);
    expect(sent).toEqual([`POST /api/environments/${envId}/stop`]);
  });

  test("a work item's turn starting there: Kill asks with its line before KubeCoder's text", async ({ people, projects, controller, chatScreen, page }) => {
    // The environment the start creates is held `provisioning`, the work item's turn starting there.
    await controller.settleCreates(null);
    const { envId } = await startWork({ people, projects }, 'starting');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const name = await shown(popup, envId, true);
    const sent = writes(page, envId);

    await pressButton(popup, envId, 'kill');
    await expectAsked(page, 'kill', name, [running(name), TEXTS.kill]);
    expect(sent).toEqual([]);
  });

  test('a work item bound there between its turns: Reset and Delete add its line, read as the question opens; Kill and Restart ask as KubeCoder\'s do, and Stop asks nothing', async ({
    people,
    projects,
    controller,
    chatScreen,
    page,
  }) => {
    const { project, work, envId } = await startWork({ people, projects }, 'running');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const name = await shown(popup, envId, true);
    const reads = warningReads(page, envId);

    await pressMenu(popup, envId, 'delete');
    await expectAsked(page, 'delete', name, [running(name), TEXTS.delete]);
    // Stopped, the work item waits on you, bound to its environment.
    await projects.stop(work);
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('stopped');
    await pressMenu(popup, envId, 'delete');
    await expectAsked(page, 'delete', name, [holds(name), TEXTS.delete]);
    expect(reads).toHaveLength(2);
    await pressMenu(popup, envId, 'restart');
    await expectAsked(page, 'restart', name, [TEXTS.restart]);

    const sent = writes(page, envId);
    await popup.env(envId).hover();
    const stopped = formEvent(page, 'stop', envId, 'success');
    await popup.button(envId, 'stop').click();
    await stopped;
    await expect(askOf(page, ASKS.stop).root).toHaveCount(0);
    expect(sent).toEqual([`POST /api/environments/${envId}/stop`]);
    expect(reads).toHaveLength(4);

    await expect.poll(() => popup.verbs(envId)).toEqual(['start']);
    await pressMenu(popup, envId, 'reset');
    await expectAsked(page, 'reset', name, [holds(name), TEXTS.reset]);
    await controller.setStatus(envId, 'starting');
    await expect.poll(() => popup.verbs(envId)).toEqual(['kill']);
    await pressButton(popup, envId, 'kill');
    await expectAsked(page, 'kill', name, [TEXTS.kill]);
    expect(sent).toEqual([`POST /api/environments/${envId}/stop`]);
  });

  test("the store: Stop, Kill, Restart, Reset and Delete ask with the store's line before KubeCoder's text", async ({
    people,
    controller,
    chats,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const store = chats.store;
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const name = await shown(popup, store, false);
    const sent = writes(page, store);

    try {
      await expect.poll(() => popup.verbs(store)).toEqual(['stop']);
      await pressButton(popup, store, 'stop');
      await expectAsked(page, 'stop', name, [STORE_LINE]);
      await pressMenu(popup, store, 'restart');
      await expectAsked(page, 'restart', name, [STORE_LINE, TEXTS.restart]);
      await pressMenu(popup, store, 'delete');
      await expectAsked(page, 'delete', name, [STORE_LINE, TEXTS.delete]);

      await controller.setStatus(store, 'starting');
      await expect.poll(() => popup.verbs(store)).toEqual(['kill']);
      await pressButton(popup, store, 'kill');
      await expectAsked(page, 'kill', name, [STORE_LINE, TEXTS.kill]);

      // Stopped cleanly, it stands on the hidden list.
      await controller.setStatus(store, 'stopped');
      await shown(popup, store, true);
      await expect.poll(() => popup.verbs(store)).toEqual(['start']);
      await pressMenu(popup, store, 'reset');
      await expectAsked(page, 'reset', name, [STORE_LINE, TEXTS.reset]);
      expect(sent).toEqual([]);
    } finally {
      await controller.setStatus(store, 'running');
    }
  });
});
