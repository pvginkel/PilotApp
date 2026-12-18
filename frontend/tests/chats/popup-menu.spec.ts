/**
 * The Environments popup's row menu (F177.4, F177.7, F177.8, F177.12), on a new chat's page: its
 * verbs by state, KubeCoder's `CONTEXT_MENU`, behind the ⋯ (Rename's field, `popup-rename.spec.ts`); its openings — the ⋯ at the row's right
 * end, a right-click at the pointer, Shift+F10 or the menu key on one of the row's buttons, a
 * phone's tap on the row — one at a time, and its keys; Restart, Reset and Delete asking first in
 * KubeCoder's words, the menu shrinking to the verb with the question under it; a refusal a toast;
 * a verb pressed on an environment the fleet no longer holds, or one its state no longer offers, a
 * toast with nothing sent.
 *
 * The worker's fleet holds what its earlier specs left there, so a spec names its environments
 * uniquely. A warning issue keeps a stopped environment of yours on the default list.
 */

import type { Locator, Page, Request } from '@playwright/test';
import { NO_LIMIT, type Controller } from '../support/controller';
import { askOf } from '../support/ask';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';

const PHONE = { width: 390, height: 844 };
const TEXTS = {
  restart:
    'The pod is recreated against the on-disk configuration, so running sessions and tool-container state go with it. A configuration the controller refuses is reported without touching the running environment.',
  reset:
    "This wipes the environment's storage — /work, the persistent home folders and the services' data — then rebuilds it from the repository's manifest and brings it back up. The environment keeps its id, its address and its DNS name.",
  delete: "This removes the pod, the environment's storage, its load-balancer address and its .home DNS name. The shared home folder is kept.",
};
const WORDS: Record<string, string> = { restart: 'Restart', reset: 'Reset', delete: 'Delete', rename: 'Rename' };

/** A unique id for a spec's environment, lower-case. */
const envId = () => makeUnique('env').toLowerCase();

/** An id that sorts before any other, so that its row sits at the top of the list and a question under its menu has the room below it. */
const topId = () => makeUnique('env-0').toLowerCase();

/** An id that sorts after `env-5…` and before the letters. */
const lastId = () => makeUnique('env-99999').toLowerCase();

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
    if (request.method() !== 'GET' && (path === `/api/environments/${id}` || path.startsWith(`/api/environments/${id}/`))) sent.push(`${request.method()} ${path}`);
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

/** A box, in the window's pixels, rounded. */
async function box(locator: Locator) {
  const { x, y, width, height } = (await locator.boundingBox())!;
  return { left: Math.round(x), top: Math.round(y), right: Math.round(x + width), bottom: Math.round(y + height) };
}

type Box = Awaited<ReturnType<typeof box>>;

/** The menu stands `gap` under what it opened under, or `gap` over it where the window has no room under it. */
function expectPlaced(page: Page, menu: Box, under: Pick<Box, 'top' | 'bottom'>, gap: number) {
  const height = page.viewportSize()!.height;
  const room = under.bottom + gap + (menu.bottom - menu.top) <= height - 8;
  const [at, expected] = room ? [menu.top, under.bottom + gap] : [menu.bottom, under.top - gap];
  expect(Math.abs(at - expected)).toBeLessThanOrEqual(1);
}

test.describe("The popup's row menu", () => {
  test("a row's menu by state, KubeCoder's CONTEXT_MENU, behind its ⋯", async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    const at = envId();
    const menus: [Status, string[]][] = [
      ['running', ['restart', 'delete', 'rename']],
      ['stopped', ['reset', 'delete', 'rename']],
      ['error', ['delete', 'rename']],
      ['provisioning', ['delete', 'rename']],
      ['starting', ['delete', 'rename']],
      ['stopping', ['rename']],
      ['deleting', ['delete']],
    ];
    for (const [status] of menus) await add(controller, `${at}-${status}`, status, { warned: status === 'stopped' });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;

    for (const [status, verbs] of menus) {
      const id = `${at}-${status}`;
      await expect(popup.env(id)).toBeVisible();
      await popup.env(id).hover();
      await popup.more(id).click();
      await expect(popup.menu).toHaveAttribute('role', 'menu');
      expect(await popup.menuVerbs()).toEqual(verbs);
      await expect(popup.menu.getByRole('menuitem')).toHaveText(verbs.map((verb) => WORDS[verb]));
      await page.keyboard.press('Escape');
      await expect(popup.menu).toHaveCount(0);
    }

    const more = popup.more(`${at}-running`);
    await expect(more).toHaveAttribute('title', 'More Actions…');
    await expect(more).toHaveAccessibleName(`More actions on ${at}-running`);
    await expect(more).toHaveAttribute('aria-haspopup', 'menu');
  });

  test("opens under its ⋯ at the row's right end, the row tinted and its buttons shown while it is open; its ⋯ again closes it, another row's opens in its place", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const first = await add(controller, topId(), 'running');
    // Rows between the two: the first's open menu is three verbs tall, and covers the rows under it.
    for (let i = 0; i < 4; i++) await add(controller, makeUnique('env-5').toLowerCase(), 'running');
    const second = await add(controller, lastId(), 'running');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;

    await popup.env(first).hover();
    await popup.more(first).click();
    await expect(popup.menu).toBeVisible();
    const [more, menu] = [await box(popup.more(first)), await box(popup.menu)];
    expect(menu.right).toBe(more.right);
    expectPlaced(page, menu, more, 4);
    await expect(popup.more(first)).toHaveAttribute('aria-expanded', 'true');
    await expect(popup.env(first)).toHaveClass(/\bmenu-on\b/);

    // Away from the pointer, the row keeps its tint and its buttons.
    await popup.title.hover();
    await expect(popup.env(first)).not.toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
    expect((await popup.acts(first).boundingBox())!.width).toBeGreaterThan(0);

    // Its ⋯ again closes it.
    await popup.env(first).hover();
    await popup.more(first).click();
    await expect(popup.menu).toHaveCount(0);
    await expect(popup.env(first)).not.toHaveClass(/\bmenu-on\b/);
    await expect(popup.more(first)).toHaveAttribute('aria-expanded', 'false');

    // Another row's ⋯ opens that row's in its place.
    await popup.more(first).click();
    await expect(popup.menu).toBeVisible();
    await popup.env(second).hover();
    await popup.more(second).click();
    await expect(popup.menu).toHaveCount(1);
    await expect(popup.env(second)).toHaveClass(/\bmenu-on\b/);
    await expect(popup.env(first)).not.toHaveClass(/\bmenu-on\b/);
    expect((await box(popup.menu)).right).toBe((await box(popup.more(second))).right);

    // A press elsewhere in the popup closes it, the popup staying open.
    await popup.title.click();
    await expect(popup.menu).toHaveCount(0);
    await expect(popup.root).toBeVisible();
  });

  test('a right-click opens it at the pointer, Shift+F10 and the menu key on one of the row\'s buttons under the row; ↓ and ↑ move over its verbs; Esc closes it, the focus back where it came from', async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'running');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const row = popup.env(id);
    await expect(row).toBeVisible();

    // Measured where the click finds it: the worker's earlier specs may have left the list long.
    await row.scrollIntoViewIfNeeded();
    const { left, top } = await box(row);
    await row.click({ button: 'right', position: { x: 60, y: 10 } });
    await expect(popup.menu).toBeVisible();
    const pointed = await box(popup.menu);
    expect(pointed.left).toBe(left + 60);
    expectPlaced(page, pointed, { top: top + 10, bottom: top + 10 }, 0);
    await expect(popup.menuItem('restart')).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(popup.menu).toHaveCount(0);
    await expect(popup.root).toBeVisible();

    // Shift+F10 on its Stop: under the row, from its left.
    await page.keyboard.press('Shift');
    await popup.button(id, 'stop').focus();
    await page.keyboard.press('Shift+F10');
    await expect(popup.menu).toBeVisible();
    const rowBox = await box(row);
    const keyed = await box(popup.menu);
    expect(keyed.left).toBe(rowBox.left + 40);
    expectPlaced(page, keyed, { top: rowBox.bottom, bottom: rowBox.bottom }, 0);
    await expect(popup.menuItem('restart')).toBeFocused();
    await page.keyboard.press('ArrowDown');
    await expect(popup.menuItem('delete')).toBeFocused();
    await page.keyboard.press('ArrowDown');
    await expect(popup.menuItem('rename')).toBeFocused();
    await page.keyboard.press('ArrowDown');
    await expect(popup.menuItem('restart')).toBeFocused();
    await page.keyboard.press('ArrowUp');
    await expect(popup.menuItem('rename')).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(popup.menu).toHaveCount(0);
    await expect(popup.button(id, 'stop')).toBeFocused();
    await expect(popup.root).toBeVisible();

    // The menu key on its ⋯.
    await popup.more(id).focus();
    await page.keyboard.press('ContextMenu');
    await expect(popup.menu).toBeVisible();
    await expect(popup.menuItem('restart')).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(popup.menu).toHaveCount(0);
    await expect(popup.more(id)).toBeFocused();
  });

  test("Restart asks first, KubeCoder's question in the danger's colour, the menu shrinking to the verb; Cancel and a press outside close both and send nothing", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = await add(controller, topId(), 'running');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const ask = askOf(page, 'chats.envs.popup.env.menu.restart.ask');
    const sent = writes(page, id);

    await popup.env(id).hover();
    await popup.more(id).click();
    await popup.menuItem('restart').click();
    await expect(ask.root).toHaveAttribute('role', 'dialog');
    await expect(ask.head).toHaveText(`Restart ${id}?`);
    await expect(ask.lines).toHaveText([TEXTS.restart]);
    await expect(ask.yes).toHaveText('Restart');
    await expect(ask.yes).toHaveClass(/\bbtn-danger\b/);
    await expect(ask.yes).toHaveAttribute('title', `Restart ${id}`);
    await expect(ask.cancel).toBeFocused();
    // The menu is the verb alone, the question under it.
    expect(await popup.menuVerbs()).toEqual(['restart']);
    await expect(popup.menuItem('restart')).toHaveClass(/\basking\b/);
    expect((await box(ask.root)).top).toBeGreaterThan((await box(popup.menuItem('restart'))).bottom);

    await ask.cancel.click();
    await expect(ask.root).toHaveCount(0);
    await expect(popup.menu).toHaveCount(0);
    await expect(popup.more(id)).toBeFocused();

    await popup.env(id).hover();
    await popup.more(id).click();
    await popup.menuItem('restart').click();
    await expect(ask.root).toBeVisible();
    await ask.layer.click({ position: { x: 5, y: 5 } });
    await expect(ask.root).toHaveCount(0);
    await expect(popup.menu).toHaveCount(0);
    await expect(popup.root).toBeVisible();
    expect(sent).toEqual([]);
  });

  test('Esc drops the question alone, the menu whole again with the focus on its verb; Esc again closes the menu, the focus back on the ⋯', async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'stopped', { warned: true });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const ask = askOf(page, 'chats.envs.popup.env.menu.delete.ask');

    await popup.env(id).hover();
    await popup.more(id).click();
    await popup.menuItem('delete').click();
    await expect(ask.cancel).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(ask.root).toHaveCount(0);
    await expect.poll(() => popup.menuVerbs()).toEqual(['reset', 'delete', 'rename']);
    await expect(popup.menuItem('delete')).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(popup.menu).toHaveCount(0);
    await expect(popup.more(id)).toBeFocused();
    await expect(popup.root).toBeVisible();
  });

  test('Restart, Reset and Delete do it once asked, the question and the menu going, a Delete with no toast', async ({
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
      [running, 'restart', `POST /api/environments/${running}/restart`],
      [stopped, 'reset', `POST /api/environments/${stopped}/reset`],
      [failed, 'delete', `DELETE /api/environments/${failed}`],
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

  test("a refusal is a toast in KubeCoder's words, the question standing", async ({ people, controller, chatScreen, toastHelper, page }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'running');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await expect(popup.env(id)).toBeVisible();
    await controller.outage(true);

    const ask = askOf(page, 'chats.envs.popup.env.menu.restart.ask');
    await popup.env(id).hover();
    await popup.more(id).click();
    await popup.menuItem('restart').click();
    const refused = formEvent(page, 'restart', id, 'error');
    await ask.yes.click();
    await refused;
    await toastHelper.waitForToastWithText(`Could not restart ${id} — the controller does not answer`);
    await expect(ask.yes).toBeEnabled();
    expect(await popup.menuVerbs()).toEqual(['restart']);
    await ask.cancel.click();
    await expect(ask.root).toHaveCount(0);
    await expect(popup.menu).toHaveCount(0);
    await expect(popup.root).toBeVisible();
  });

  test("a refusal's toast gives the controller's title and its detail", async ({ people, controller, chatScreen, toastHelper, page }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'running');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await expect(popup.env(id)).toBeVisible();
    await controller.noLimit();

    const ask = askOf(page, 'chats.envs.popup.env.menu.restart.ask');
    await popup.env(id).hover();
    await popup.more(id).click();
    await popup.menuItem('restart').click();
    const refused = formEvent(page, 'restart', id, 'error');
    await ask.yes.click();
    await refused;
    await toastHelper.waitForToastWithText(`Could not restart ${id} — ${NO_LIMIT.title} — ${NO_LIMIT.detail}`);
    await expect(ask.yes).toBeEnabled();
  });

  test('a verb pressed on an environment the fleet no longer holds, or one its state no longer offers, toasts and sends nothing', async ({
    people,
    controller,
    chatScreen,
    deploymentSse,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const id = await add(controller, envId(), 'running', { warned: true });
    await page.clock.install();
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await popup.env(id).hover();
    await popup.more(id).click();
    await expect(popup.menuItem('restart')).toBeVisible();
    const sent = writes(page, id);

    // The page's timers stand still: the fleet the browser holds moves on before its rows are drawn again.
    // eslint-disable-next-line no-restricted-properties -- The page's own clock, read to pause it.
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
    const changed = (match: (data: { environments: { env_id: string; status: string }[]; left: string[] }) => boolean) =>
      waitForSseEvent(page, { streamId: 'fleet_changed', phase: 'message', matcher: (event) => match(event.data as never) });

    const stopped = changed(({ environments }) => environments.some((environment) => environment.env_id === id && environment.status === 'stopped'));
    await controller.setStatus(id, 'stopped');
    await stopped;
    await popup.menuItem('restart').dispatchEvent('click');
    await toastHelper.expectErrorToast(`${id} is stopped now — Restart is no longer offered on it.`);
    await page.clock.resume();
    // Its toast dismissed, the menu stands, its verbs the state's now: a press on a toast is none outside it.
    await expect.poll(() => popup.menuVerbs()).toEqual(['reset', 'delete', 'rename']);

    // eslint-disable-next-line no-restricted-properties -- The page's own clock, read to pause it.
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
    const left = changed((data) => data.left.includes(id));
    await controller.removeEnvironment(id);
    await left;
    await popup.menuItem('delete').dispatchEvent('click');
    await toastHelper.expectErrorToast(`${id} is no longer in the fleet.`);
    await page.clock.resume();
    await expect(popup.env(id)).toHaveCount(0);
    await expect(popup.menu).toHaveCount(0);
    expect(sent).toEqual([]);
  });

  test("on a phone a tap on the row off its buttons opens it at the row's right end; on another row that one's in its place, on the same row closes it; a tap on a row's button closes it and acts", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const first = await add(controller, envId(), 'running', { warned: true });
    const second = await add(controller, envId(), 'running', { warned: true });
    await page.setViewportSize(PHONE);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const name = (id: string) => popup.env(id).getByTestId('chats.envs.popup.env.name');
    await expect(popup.env(first)).toBeVisible();
    await expect(popup.more(first)).toHaveCount(0);

    await name(first).click();
    await expect(popup.menu).toBeVisible();
    const [row, menu] = [await box(popup.env(first)), await box(popup.menu)];
    expect(menu.right).toBe(Math.min(row.right, PHONE.width - 8));
    expectPlaced(page, menu, row, 4);
    await expect(popup.env(first)).toHaveClass(/\bmenu-on\b/);

    await name(second).click();
    await expect(popup.menu).toHaveCount(1);
    await expect(popup.env(second)).toHaveClass(/\bmenu-on\b/);
    await expect(popup.env(first)).not.toHaveClass(/\bmenu-on\b/);
    await name(second).click();
    await expect(popup.menu).toHaveCount(0);

    // Its verbs take a tap, the question with them.
    const ask = askOf(page, 'chats.envs.popup.env.menu.delete.ask');
    await name(first).click();
    await popup.menuItem('delete').click();
    await expect(ask.root).toBeVisible();
    await ask.cancel.click();
    await expect(popup.menu).toHaveCount(0);

    // A tap on a row's button with the menu open closes it and acts.
    const sent = writes(page, first);
    await name(first).click();
    await expect(popup.menu).toBeVisible();
    const stopped = formEvent(page, 'stop', first, 'success');
    await popup.button(first, 'stop').click();
    await stopped;
    await expect(popup.menu).toHaveCount(0);
    expect(sent).toEqual([`POST /api/environments/${first}/stop`]);
  });
});
