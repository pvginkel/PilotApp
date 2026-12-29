/**
 * The Environments popup's row buttons on the real stack (F177.4, F177.6, F177.8, F177.12), on a new
 * chat's page: a Start of one of yours on the hidden list taking the view back to the default list
 * and a managed one's leaving it there; Stop, and Kill once asked, reaching KubeCoder, the row
 * following the state live; a refusal of Kill, Start or Rename a toast in KubeCoder's words. The
 * buttons by state, how they show, a Start and a Retry that wait, a press that waits, Kill's
 * question and a press the fleet has left behind are
 * src/components/environments/env-buttons.browser.test.tsx's.
 *
 * The worker's fleet holds what its earlier specs left there, so a spec names its environments
 * uniquely. A warning issue keeps a stopped environment of yours on the default list: a stop or a
 * kill drops the errors and keeps the warnings.
 */

import type { Page, Request } from '@playwright/test';
import type { Controller } from '../support/controller';
import { askOf } from '../support/ask';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';

/** A unique id for a spec's environment, lower-case. */
const envId = () => makeUnique('env').toLowerCase();

type Status = 'provisioning' | 'starting' | 'running' | 'stopping' | 'stopped' | 'deleting' | 'error';

/** Adds an environment named as its id, of yours or managed by `managedBy`, carrying a warning where `warned`; returns its id. */
async function add(controller: Controller, id: string, status: Status, { managedBy = null, warned = false }: { managedBy?: string | null; warned?: boolean } = {}) {
  await controller.addEnvironment(id, 'example/Example', { name: id, status, managedBy });
  if (warned) await controller.addIssue(id, { severity: 'warning', title: 'Its worker is outdated' });
  return id;
}

/** The POSTs the page sends on the environment's routes, from now on. */
function posts(page: Page, id: string): Request[] {
  const sent: Request[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname.startsWith(`/api/projects/ui/environments/${id}/`)) sent.push(request);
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

test.describe("The popup's row buttons", () => {
  test('Start on one of yours on the hidden list starts it and takes the view back to the default list; a managed one stays hidden', { tag: ['@core', '@wire'] }, async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const mine = await add(controller, envId(), 'stopped');
    await controller.settleStarts(mine, null);
    const managed = await add(controller, envId(), 'stopped', { managedBy: 'pilot' });
    await controller.settleStarts(managed, null);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;

    // A managed one's start leaves the view on the hidden list, the row coming up there.
    await popup.swap.click();
    await popup.env(managed).hover();
    const managedAccepted = formEvent(page, 'start', managed, 'success');
    await popup.button(managed, 'start').click();
    await managedAccepted;
    await expect(popup.env(managed).locator('svg.ek-state')).toHaveAttribute('data-icon', 'play-circle');
    await expect.poll(() => popup.verbs(managed)).toEqual(['kill']);
    await expect(popup.description).toHaveText('hidden');

    // One of yours: once KubeCoder accepts it, the default list, its row coming up there.
    await popup.env(mine).hover();
    const accepted = formEvent(page, 'start', mine, 'success');
    await popup.button(mine, 'start').click();
    await accepted;
    await expect(popup.swap).toHaveAttribute('title', 'Show hidden environments');
    await expect(popup.env(mine).locator('svg.ek-state')).toHaveAttribute('data-icon', 'play-circle');
    await expect.poll(() => popup.verbs(mine)).toEqual(['kill']);
  });

  test('Stop stops it, the row following the state, the focus going on to the row\'s button', { tag: '@wire' }, async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'running', { warned: true });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const sent = posts(page, id);

    await page.keyboard.press('Shift');
    await popup.button(id, 'stop').focus();
    const stopped = formEvent(page, 'stop', id, 'success');
    await page.keyboard.press('Enter');
    await stopped;
    expect(sent.map((request) => new URL(request.url()).pathname)).toEqual([`/api/projects/ui/environments/${id}/stop`]);
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'vm-outline');
    await expect.poll(() => popup.verbs(id)).toEqual(['start']);
    await expect(popup.button(id, 'start')).toBeFocused();
  });

  test('Kill, once asked, kills it, the row following the state', { tag: '@wire' }, async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'starting', { warned: true });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const ask = askOf(page, 'chats.envs.popup.env.kill.ask');
    const sent = posts(page, id);

    await popup.env(id).hover();
    await popup.button(id, 'kill').click();
    await expect(ask.root).toBeVisible();
    expect(sent).toEqual([]);
    const killed = formEvent(page, 'kill', id, 'success');
    await ask.yes.click();
    await killed;
    await expect(ask.root).toHaveCount(0);
    expect(sent.map((request) => new URL(request.url()).pathname)).toEqual([`/api/projects/ui/environments/${id}/kill`]);
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'vm-outline');
    await expect.poll(() => popup.verbs(id)).toEqual(['start']);
    await expect(popup.root).toBeVisible();
  });

  test("a refusal is a toast in KubeCoder's words, Kill's question standing, a Rename's name as it was", { tag: '@wire' }, async ({ people, controller, chatScreen, toastHelper, page }) => {
    await people.signIn();
    const starting = await add(controller, envId(), 'starting', { warned: true });
    const stopped = await add(controller, envId(), 'stopped', { warned: true });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await expect(popup.env(stopped)).toBeVisible();
    await controller.outage(true);

    const ask = askOf(page, 'chats.envs.popup.env.kill.ask');
    await popup.env(starting).hover();
    await popup.button(starting, 'kill').click();
    const refused = formEvent(page, 'kill', starting, 'error');
    await ask.yes.click();
    await refused;
    await toastHelper.waitForToastWithText(`Could not kill ${starting} — the controller does not answer`);
    await expect(ask.yes).toBeEnabled();
    await ask.cancel.click();
    await expect(ask.root).toHaveCount(0);

    // Its toast dismissed, the popup stays open: a press on a toast is not one outside it.
    await popup.env(stopped).hover();
    await popup.button(stopped, 'start').click();
    await toastHelper.expectErrorToast(`Could not start ${stopped} — the controller does not answer`);
    await expect.poll(() => popup.verbs(stopped)).toEqual(['start']);
    await expect(popup.root).toBeVisible();

    // A name KubeCoder never took leaves the row's as it was.
    await popup.env(stopped).hover();
    await popup.more(stopped).click();
    await popup.menuItem('rename').click();
    await popup.renameField(stopped).fill('Never taken');
    await popup.renameField(stopped).press('Enter');
    await toastHelper.waitForToastWithText(`Could not rename ${stopped} — the controller does not answer`);
    await expect(popup.env(stopped).getByTestId('chats.envs.popup.env.name')).toHaveText(stopped);
  });
});
