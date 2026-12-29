/**
 * Pilot's warnings in the Environments popup's questions (F177.9, F177.13), on a new chat's page,
 * read from Pilot's record as each question opens: with a work item's turn running there and with
 * one bound there between its turns. Which verb asks with which lines is
 * src/components/environments/env-warned.browser.test.tsx's; the store's line on the five is
 * src/lib/env-warnings.test.ts's.
 *
 * A work item's environment is one of Pilot's pool, managed by Pilot, on the hidden list while it is
 * clean.
 */

import type { Page, Request } from '@playwright/test';
import { askOf } from '../support/ask';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import type { EnvPopupPage } from '../support/page-objects/chat-screen-page';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';

const TITLE = 'Moving the shed sensors';
const DELETE_TEXT = "This removes the pod, the environment's storage, its load-balancer address and its .home DNS name. The shared home folder is kept.";
const BREAKS = 'Stopping it breaks that run.';

const running = (name: string) => `${name} is running the work item “${TITLE}”.`;
const holds = (name: string) => `${name} holds the work item “${TITLE}”; its next turn resumes there.`;

/** A work item started in a project of the signed-in person's, once it runs: its id and its environment's. */
async function startWork({ people, projects }: { people: People; projects: Projects }) {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Warned'), members: [me.handle!] });
  const work = await projects.startWork(project, { title: TITLE, brief: 'Move the sensors.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id } = await projects.environment(project, work);
  return { project, work, envId: id };
}

/** The writes the page sends on the environment, from now on: "<method> <path>". */
function writes(page: Page, id: string): string[] {
  const sent: string[] = [];
  page.on('request', (request: Request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() !== 'GET' && (path === `/api/projects/ui/environments/${id}` || path.startsWith(`/api/projects/ui/environments/${id}/`))) sent.push(`${request.method()} ${path}`);
  });
  return sent;
}

/** The reads of Pilot's warnings on the environment the page sends, from now on. */
function warningReads(page: Page, id: string): Request[] {
  const read: Request[] = [];
  page.on('request', (request: Request) => {
    if (request.method() === 'GET' && new URL(request.url()).pathname === `/api/projects/ui/environments/${id}/warnings`) read.push(request);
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

/** The environment's label, in its row on the hidden list. */
async function shown(popup: EnvPopupPage, id: string): Promise<string> {
  await popup.swap.click();
  await expect(popup.env(id)).toBeVisible();
  return (await popup.env(id).getByTestId('chats.envs.popup.env.name').textContent())!;
}

/** Presses the row's Stop. */
async function pressStop(popup: EnvPopupPage, id: string) {
  await popup.env(id).hover();
  await popup.button(id, 'stop').click();
}

/** Presses Delete in the row's menu. */
async function pressDelete(popup: EnvPopupPage, id: string) {
  await popup.env(id).hover();
  await popup.more(id).click();
  await popup.menuItem('delete').click();
}

const ASKS = { stop: 'chats.envs.popup.env.stop.ask', delete: 'chats.envs.popup.env.menu.delete.ask' };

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
  test("the record is read as each question opens: Stop asks with a running work item's line, Delete with one bound there between its turns, and Stop then asks nothing", { tag: '@wire' }, async ({
    people,
    projects,
    chatScreen,
    page,
  }) => {
    const { project, work, envId } = await startWork({ people, projects });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const name = await shown(popup, envId);
    const reads = warningReads(page, envId);
    const sent = writes(page, envId);

    await pressStop(popup, envId);
    await expectAsked(page, 'stop', name, [running(name), BREAKS]);
    // Stopped, the work item waits on you, bound to its environment.
    await projects.stop(work);
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('stopped');
    await pressDelete(popup, envId);
    await expectAsked(page, 'delete', name, [holds(name), DELETE_TEXT]);
    expect(reads).toHaveLength(2);
    expect(sent).toEqual([]);

    const stopped = formEvent(page, 'stop', envId, 'success');
    await pressStop(popup, envId);
    await stopped;
    await expect(askOf(page, ASKS.stop).root).toHaveCount(0);
    expect(sent).toEqual([`POST /api/projects/ui/environments/${envId}/stop`]);
    expect(reads).toHaveLength(3);
    await expect.poll(() => popup.verbs(envId)).toEqual(['start']);
  });
});
