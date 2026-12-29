/**
 * The verbs of the Environments popup's row menu on KubeCoder (F177.7, F177.8), on a new chat's page:
 * Restart, Reset and Delete, each asked first in KubeCoder's words, do it once, the question and the
 * menu going (Rename is `popup-rename.spec.ts`'s). The menu's verbs by state, its openings, its
 * place and its keys, each way out of the question, a refusal and a press on what the fleet no longer
 * offers are env-menu.browser.test.tsx's, in src/components/environments/.
 *
 * The worker's fleet holds what its earlier specs left there, so a spec names its environments
 * uniquely. A warning issue keeps a stopped environment of yours on the default list.
 */

import type { Page, Request } from '@playwright/test';
import type { Controller } from '../support/controller';
import { askOf } from '../support/ask';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';

const TEXTS = {
  restart:
    'The pod is recreated against the on-disk configuration, so running sessions and tool-container state go with it. A configuration the controller refuses is reported without touching the running environment.',
  reset:
    "This wipes the environment's storage — /work, the persistent home folders and the services' data — then rebuilds it from the repository's manifest and brings it back up. The environment keeps its id, its address and its DNS name.",
  delete: "This removes the pod, the environment's storage, its load-balancer address and its .home DNS name. The shared home folder is kept.",
};
const WORDS: Record<string, string> = { restart: 'Restart', reset: 'Reset', delete: 'Delete' };

/** A unique id for a spec's environment, lower-case. */
const envId = () => makeUnique('env').toLowerCase();

type Status = 'provisioning' | 'starting' | 'running' | 'stopping' | 'stopped' | 'deleting' | 'error';

/** Adds an environment of yours named as its id, carrying a warning where `warned`; returns its id. */
async function add(controller: Controller, id: string, status: Status, { warned = false }: { warned?: boolean } = {}) {
  await controller.addEnvironment(id, 'example/Example', { name: id, status, managedBy: null });
  if (warned) await controller.addIssue(id, { severity: 'warning', title: 'Its worker is outdated' });
  return id;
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

/** The form event of the popup's act `verb` on the environment, `success` or `error`. */
const formEvent = (page: Page, verb: string, id: string, phase: 'success' | 'error') =>
  waitTestEvent<{ formId: string; phase: string; fields?: { env?: string } }>(
    page,
    'form',
    (event) => event.formId === `envs.${verb}` && event.phase === phase && event.fields?.env === id,
  );

test.describe("The popup's row menu", () => {
  test('Restart, Reset and Delete do it once asked, the question and the menu going, a Delete with no toast', { tag: ['@core', '@wire'] }, async ({
    people,
    controller,
    chatScreen,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const running = await add(controller, envId(), 'running', { warned: true });
    const stopped = await add(controller, envId(), 'stopped', { warned: true });
    const failed = await add(controller, envId(), 'error');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;

    const acts: [string, 'restart' | 'reset' | 'delete', string][] = [
      [running, 'restart', `POST /api/projects/ui/environments/${running}/restart`],
      [stopped, 'reset', `POST /api/projects/ui/environments/${stopped}/reset`],
      [failed, 'delete', `DELETE /api/projects/ui/environments/${failed}`],
    ];
    for (const [id, verb, write] of acts) {
      const ask = askOf(page, `chats.envs.popup.env.menu.${verb}.ask`);
      const sent = writes(page, id);
      await popup.env(id).hover();
      await popup.more(id).click();
      await popup.menuItem(verb).click();
      await expect(ask.head).toHaveText(`${WORDS[verb]} ${id}?`);
      await expect(ask.lines).toHaveText([TEXTS[verb]]);
      await expect(ask.yes).toHaveText(WORDS[verb]);
      await expect(ask.yes).toHaveClass(/\bbtn-danger\b/);
      const done = formEvent(page, verb, id, 'success');
      await ask.yes.click();
      await done;
      await expect(ask.root).toHaveCount(0);
      await expect(popup.menu).toHaveCount(0);
      expect(sent).toEqual([write]);
    }
    await expect(popup.env(failed)).toHaveCount(0);
    await toastHelper.expectNoToast();
    await expect(popup.root).toBeVisible();
  });
});
