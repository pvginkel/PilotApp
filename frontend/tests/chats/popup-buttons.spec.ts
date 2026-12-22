/**
 * The Environments popup's row buttons (F177.4, F177.6, F177.8, F177.12), on a new chat's page: the
 * button by state, KubeCoder's icons and titles, shown under the pointer, on the keyboard's focus
 * and always on a phone; Start and Retry, Pilot's one start for a person, a Start waiting on
 * KubeCoder's answer turning the row's icon to the grey loader with no second Start offered, its
 * mark the browser's and going on when the popup closes, and a Start of one of yours on the hidden
 * list taking the view back to the default list; Stop and Kill, presses that write, Kill asking
 * first in KubeCoder's words; a refusal a toast in KubeCoder's words; a press on an environment the
 * fleet no longer holds, or on a verb its state no longer offers, a toast with nothing sent.
 *
 * The worker's fleet holds what its earlier specs left there, so a spec names its environments
 * uniquely. A warning issue keeps a stopped environment of yours on the default list: a stop or a
 * kill drops the errors and keeps the warnings.
 */

import type { Locator, Page, Request } from '@playwright/test';
import { NO_LIMIT, type Controller } from '../support/controller';
import { askOf } from '../support/ask';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import { slowNetwork } from '../support/network';

const PHONE = { width: 390, height: 844 };
const SPINNER = '.lucide-loader-circle';
const KILL_TEXT =
  "The pod is force-removed at zero grace to recover a stuck environment. The environment's storage, its address and its DNS name are kept, and it can be started again.";
const CAPPED = 'node example-node is at its environment limit';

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
    if (request.method() === 'POST' && new URL(request.url()).pathname.startsWith(`/api/environments/${id}/`)) sent.push(request);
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

/**
 * Presses the button in the page as the fleet the browser holds moves on, before its rows are drawn
 * again from the change: the change of `fleet_changed` that has the environment at `status`, or, at
 * null, has it leave. The page's SSE test event comes before the change is written, and the press it
 * queues runs as soon as the event's handler has returned, ahead of whatever draws the rows again:
 * TanStack Query tells them through a timer, and React renders in tasks of its scheduler's.
 */
async function pressAsItMoves(button: Locator, change: { env: string; status: string | null }): Promise<void> {
  await button.evaluate((element, { env, status }) => {
    type Emit = (event: { kind: string; streamId?: string; phase?: string; data?: unknown }) => unknown;
    const bridge = window as unknown as { __playwright_emitTestEvent: Emit };
    const emit = bridge.__playwright_emitTestEvent;
    bridge.__playwright_emitTestEvent = (event) => {
      if (event.kind === 'sse' && event.streamId === 'fleet_changed' && event.phase === 'message') {
        const { environments, left } = event.data as { environments: { env_id: string; status: string }[]; left: string[] };
        const moved = status === null ? left.includes(env) : environments.some((environment) => environment.env_id === env && environment.status === status);
        if (moved) {
          bridge.__playwright_emitTestEvent = emit;
          queueMicrotask(() => (element as HTMLElement).click());
        }
      }
      return emit(event);
    };
  }, change);
}

/** The width of a box, in the window's pixels. */
const width = async (locator: Locator) => (await locator.boundingBox())!.width;

/** How the next press on the button stands a tenth of a second after its click, read later by `early()`. */
async function probe(button: Locator): Promise<void> {
  await button.evaluate((element) => {
    const look = (event: Event) => {
      if (!element.contains(event.target as Node)) return;
      document.removeEventListener('click', look, true);
      window.setTimeout(() => {
        const disabled = (element as HTMLButtonElement).disabled;
        const spinner = element.querySelector('.lucide-loader-circle') !== null;
        document.body.dataset.early = JSON.stringify({ disabled, spinner });
      }, 100);
    };
    document.addEventListener('click', look, true);
  });
}

async function early(page: Page): Promise<{ disabled: boolean; spinner: boolean }> {
  return JSON.parse((await page.locator('body').getAttribute('data-early'))!) as { disabled: boolean; spinner: boolean };
}

test.describe("The popup's row buttons", () => {
  test("a row's button by state, KubeCoder's icons and titles", async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const at = envId();
    const slots: [Status, string[]][] = [
      ['running', ['stop']],
      ['stopped', ['start']],
      ['error', ['retry', 'kill']],
      ['provisioning', ['kill']],
      ['starting', ['kill']],
      ['stopping', ['kill']],
      ['deleting', []],
    ];
    for (const [status] of slots) await add(controller, `${at}-${status}`, status, { warned: status === 'stopped' });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;

    for (const [status, verbs] of slots) await expect.poll(() => popup.verbs(`${at}-${status}`)).toEqual(verbs);

    const id = `${at}-error`;
    const titles: [string, string, string][] = [
      ['stop', `${at}-running`, 'Stop Environment'],
      ['start', `${at}-stopped`, 'Start Environment'],
      ['retry', id, 'Retry Environment'],
      ['kill', id, 'Kill Environment'],
    ];
    for (const [verb, env, title] of titles) {
      await expect(popup.button(env, verb)).toHaveAttribute('title', title);
      await expect(popup.button(env, verb)).toHaveAccessibleName(`${title}: ${env}`);
    }
    // KubeCoder's codicons: play, debug-stop (a square smaller than Lucide's), debug-restart, circle-slash.
    await expect(popup.button(`${at}-stopped`, 'start').locator('svg')).toHaveClass(/lucide-play\b/);
    await expect(popup.button(`${at}-running`, 'stop').locator('svg path')).toHaveAttribute('d', 'M6 6h12v12H6z');
    await expect(popup.button(id, 'retry').locator('svg')).toHaveClass(/lucide-rotate-cw\b/);
    await expect(popup.button(id, 'kill').locator('svg')).toHaveClass(/lucide-ban\b/);
  });

  test("shows its buttons under the pointer and on the keyboard's focus, taking no room otherwise; always on a phone", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'error', { managedBy: 'pilot' });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const row = popup.env(id);
    const badge = row.getByTestId('chats.envs.popup.env.badge');

    // Hidden, they take no room: the "M" stands at the row's end.
    expect(await width(popup.acts(id))).toBe(0);
    const end = async () => {
      const [rowBox, markBox] = [(await row.boundingBox())!, (await badge.boundingBox())!];
      return Math.round(rowBox.x + rowBox.width - (markBox.x + markBox.width));
    };
    expect(await end()).toBe(4);

    // Under the pointer they show with the ⋯, the "M" moving left, at 24 px each.
    await row.hover();
    await expect.poll(() => width(popup.acts(id))).toBe(24 + 2 + 24 + 2 + 24);
    expect(await end()).toBe(4 + 24 + 2 + 24 + 2 + 24 + 2);
    await popup.title.hover();
    await expect.poll(() => width(popup.acts(id))).toBe(0);

    // The keyboard's focus on one shows them.
    await page.keyboard.press('Shift');
    await popup.button(id, 'retry').focus();
    await expect.poll(() => width(popup.acts(id))).toBe(24 + 2 + 24 + 2 + 24);

    // On a phone, always, at 32 px each, with no ⋯: opened from the head of Chat's list.
    await page.keyboard.press('Escape');
    await page.setViewportSize(PHONE);
    await chatScreen.back.click();
    await chatScreen.list.envs.click();
    await expect(popup.root).toBeVisible();
    await expect.poll(() => width(popup.acts(id))).toBe(32 + 2 + 32);
  });

  test('Start on one of yours on the hidden list starts it and takes the view back to the default list; a managed one stays hidden', async ({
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

  test("a Start waits on KubeCoder's answer: the row's icon the loader in grey, turning under reduced motion too, no second Start, its mark going on when the popup closes", async ({
    people,
    controller,
    chatScreen,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'stopped', { warned: true });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const icon = popup.env(id).locator('svg.ek-state');
    await expect(icon).toHaveAttribute('data-icon', 'vm-outline');

    // KubeCoder refuses it at the node's cap, the room Pilot makes there tried, so that it stays stopped.
    await controller.capped();
    const restore = await slowNetwork(page, 3_000);
    await popup.env(id).hover();
    await popup.button(id, 'start').click();
    await expect(icon).toHaveAttribute('data-icon', 'loading~spin');
    await expect(icon).toHaveClass(/\bgrey\b/);
    await expect(icon).toHaveCSS('animation-name', 'spin');
    await expect.poll(() => popup.verbs(id)).toEqual([]);

    await page.keyboard.press('Escape');
    await expect(popup.root).toHaveCount(0);
    await chatScreen.list.envs.click();
    await expect(icon).toHaveAttribute('data-icon', 'loading~spin');
    await expect.poll(() => popup.verbs(id)).toEqual([]);

    // Refused: a toast in KubeCoder's words, and Start offered again.
    const refused = formEvent(page, 'start', id, 'error');
    await restore();
    await refused;
    await toastHelper.expectErrorToast(`Could not start ${id} — ${CAPPED}`);
    await expect(icon).toHaveAttribute('data-icon', 'vm-outline');
    await expect.poll(() => popup.verbs(id)).toEqual(['start']);
  });

  test("a Retry waiting on KubeCoder's answer keeps the error's icon and Retry offered, as KubeCoder's list marks Start alone", async ({
    people,
    controller,
    chatScreen,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'error');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const icon = popup.env(id).locator('svg.ek-state');
    await expect(icon).toHaveAttribute('data-icon', 'error');

    // KubeCoder refuses it at the node's cap, the room Pilot makes there tried, so that it stays in error.
    await controller.capped();
    const restore = await slowNetwork(page, 3_000);
    await popup.env(id).hover();
    const asked = page.waitForRequest((request) => request.method() === 'POST' && new URL(request.url()).pathname === `/api/environments/${id}/start`);
    await popup.button(id, 'retry').click();
    await asked;
    await expect(icon).toHaveAttribute('data-icon', 'error');
    expect(await popup.verbs(id)).toEqual(['retry', 'kill']);

    const refused = formEvent(page, 'retry', id, 'error');
    await restore();
    await refused;
    await toastHelper.expectErrorToast(`Could not retry ${id} — ${CAPPED}`);
    await expect(icon).toHaveAttribute('data-icon', 'error');
  });

  test('Retry on one in error starts it again, as Start does', async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'error');
    await controller.addIssue(id, { severity: 'error', title: 'The pod cannot start', detail: 'Its image is missing' });
    await controller.settleStarts(id, 'running');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;

    await popup.env(id).hover();
    const sent = posts(page, id);
    const accepted = formEvent(page, 'retry', id, 'success');
    await popup.button(id, 'retry').click();
    await accepted;
    expect(sent.map((request) => new URL(request.url()).pathname)).toEqual([`/api/environments/${id}/start`]);
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'vm-running');
    await expect.poll(() => popup.verbs(id)).toEqual(['stop']);
  });

  test("Stop is a press that writes: disabled at once, the spinner after a third of a second, until the controller answers; refused, a toast in KubeCoder's words and the focus back on it", async ({
    people,
    controller,
    chatScreen,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'running', { warned: true });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const stop = popup.button(id, 'stop');
    await expect(stop).toHaveCount(1);

    // The controller not answering, the environment stays as Pilot last read it while the press waits.
    await controller.outage(true);
    await page.keyboard.press('Shift');
    await stop.focus();
    await probe(stop);
    const restore = await slowNetwork(page, 1_500);
    const refused = formEvent(page, 'stop', id, 'error');
    await page.keyboard.press('Enter');
    await expect(stop).toBeDisabled();
    await expect(stop.locator(SPINNER)).toBeVisible();
    // A tenth of a second in: disabled, and no spinner yet, so that a quick write never flashes one.
    expect(await early(page)).toEqual({ disabled: true, spinner: false });
    await restore();
    await refused;
    await toastHelper.waitForToastWithText(`Could not stop ${id} — the controller does not answer`);
    await expect(stop).toBeEnabled();
    await expect(stop.locator(SPINNER)).toHaveCount(0);
    await expect(stop).toBeFocused();
  });

  test('Stop stops it, the row following the state, the focus going on to the row\'s button', async ({ people, controller, chatScreen, page }) => {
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
    expect(sent.map((request) => new URL(request.url()).pathname)).toEqual([`/api/environments/${id}/stop`]);
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'vm-outline');
    await expect.poll(() => popup.verbs(id)).toEqual(['start']);
    await expect(popup.button(id, 'start')).toBeFocused();
  });

  test("Kill asks first, KubeCoder's question in the danger's colour; Cancel sends nothing, its act kills", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'starting', { warned: true });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const kill = popup.button(id, 'kill');
    const ask = askOf(page, 'chats.envs.popup.env.kill.ask');
    const sent = posts(page, id);

    await popup.env(id).hover();
    await kill.click();
    await expect(ask.root).toHaveAttribute('role', 'dialog');
    await expect(ask.head).toHaveText(`Kill ${id}?`);
    await expect(ask.lines).toHaveText([KILL_TEXT]);
    await expect(ask.yes).toHaveText('Kill');
    await expect(ask.yes).toHaveClass(/\bbtn-danger\b/);
    await expect(ask.yes).toHaveAttribute('title', `Kill ${id}`);
    await expect(ask.cancel).toBeFocused();
    await expect(kill).toHaveClass(/\basking\b/);
    expect(await width(popup.acts(id))).toBeGreaterThan(0);
    // The popup stays open under its question, and words wider than its buttons stay within 400 px.
    expect(await width(ask.root)).toBeLessThanOrEqual(400);

    await ask.cancel.click();
    await expect(ask.root).toHaveCount(0);
    await expect(kill).toBeFocused();
    expect(sent).toEqual([]);

    await popup.env(id).hover();
    await kill.click();
    const killed = formEvent(page, 'kill', id, 'success');
    await ask.yes.click();
    await killed;
    await expect(ask.root).toHaveCount(0);
    expect(sent.map((request) => new URL(request.url()).pathname)).toEqual([`/api/environments/${id}/kill`]);
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'vm-outline');
    await expect.poll(() => popup.verbs(id)).toEqual(['start']);
    await expect(popup.root).toBeVisible();
  });

  test("a refused Start's toast gives the controller's title and its detail", async ({ people, controller, chatScreen, toastHelper, page }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'stopped', { warned: true });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await expect(popup.env(id)).toBeVisible();
    await controller.noLimit();

    const refused = formEvent(page, 'start', id, 'error');
    await popup.env(id).hover();
    await popup.button(id, 'start').click();
    await refused;
    await toastHelper.expectErrorToast(`Could not start ${id} — ${NO_LIMIT.title} — ${NO_LIMIT.detail}`);
    await expect.poll(() => popup.verbs(id)).toEqual(['start']);
  });

  test("a refusal is a toast in KubeCoder's words, Kill's question standing", async ({ people, controller, chatScreen, toastHelper, page }) => {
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
  });

  test('a press on an environment the fleet no longer holds, or on a verb its state no longer offers, toasts and sends nothing', async ({
    people,
    controller,
    chatScreen,
    deploymentSse,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'running', { warned: true });
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await expect(popup.button(id, 'stop')).toHaveCount(1);
    const sent = posts(page, id);

    // Each press comes as the fleet the browser holds moves on, before its rows are drawn again.
    await pressAsItMoves(popup.button(id, 'stop'), { env: id, status: 'stopped' });
    await controller.setStatus(id, 'stopped');
    await toastHelper.expectErrorToast(`${id} is stopped now — Stop is no longer offered on it.`);
    await expect.poll(() => popup.verbs(id)).toEqual(['start']);

    await pressAsItMoves(popup.button(id, 'start'), { env: id, status: null });
    await controller.removeEnvironment(id);
    await toastHelper.expectErrorToast(`${id} is no longer in the fleet.`);
    await expect(popup.env(id)).toHaveCount(0);
    expect(sent).toEqual([]);
  });
});
