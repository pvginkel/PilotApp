/**
 * A row's menu in the Environments popup (F177.4, F177.7, F177.8, F177.12): its verbs by state,
 * KubeCoder's `CONTEXT_MENU`, behind the ⋯; its openings, the ⋯ at the row's right end, a right-click
 * at the pointer, Shift+F10 or the menu key on one of the row's buttons and a phone's tap on the row,
 * one at a time, and its keys; Restart, Reset and Delete asking first in KubeCoder's words, the menu
 * shrinking to the verb with the question under it, and what each way out of the question leaves,
 * nothing sent; a refusal a toast; a verb pressed on an environment the fleet no longer holds, or one
 * its state no longer offers, a toast with nothing sent; and a press in the shell's page, which closes it,
 * but for one on a toast there. What a verb does on KubeCoder once asked is tests/chats/popup-menu.spec.ts's,
 * and the menu's place at a larger size env-menu-size.browser.test.tsx's.
 */

import { expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { ToastComponent, ToastStack } from 'pilot-ui';
import type { FleetEnvironment } from '@/lib/fleet';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { envPopup, EnvsOn, openedPopup, type PopupFrame } from '@/testing/env-popup';
import { environment } from '@/testing/fleet';
import { held } from 'pilot-ui/testing/held';
import { barAround } from 'pilot-ui/testing/page-around';
import { newToasts } from '@/testing/mount';

type Status = FleetEnvironment['status'];

/** A phone's zoom until a size is picked (pilot-ui's size.ts). */
const PHONE_ZOOM = 32 / 30;
const RESTART_TEXT =
  'The pod is recreated against the on-disk configuration, so running sessions and tool-container state go with it. A configuration the controller refuses is reported without touching the running environment.';
const WORDS: Record<string, string> = { restart: 'Restart', reset: 'Reset', delete: 'Delete', rename: 'Rename' };
/** A warning, which keeps a stopped environment on the default list. */
const OUTDATED: FleetEnvironment['issues'] = [{ severity: 'warning', title: 'Its worker is outdated', detail: null, time: null }];

/** An environment at `status`, listed on the default list. */
const at = (id: string, status: Status) => environment(id, { status, issues: status === 'stopped' ? OUTDATED : [] });

/** Pilot's warnings on an act: none. */
const unwarned = () => Promise.resolve([]);
/** An act's write that the controller took. */
const taken = () => Promise.resolve(null);

/** A place within the pixel a layout snaps it to. */
const near = (received: number, expected: number) => expect(Math.abs(received - expected)).toBeLessThanOrEqual(1);

/** The menu stands `gap` under what it opened under, or `gap` over it where the window has no room under it. */
function expectPlaced(menu: DOMRect, under: { top: number; bottom: number }, gap: number): void {
  if (under.bottom + gap + menu.height <= innerHeight - 8) near(menu.top, under.bottom + gap);
  else near(menu.bottom, under.top - gap);
}

/** The keyboard's focus on a button. */
async function focusOn(button: Locator): Promise<void> {
  await userEvent.keyboard('{Shift}');
  (button.element() as HTMLElement).focus();
}

test('a row’s menu by state, KubeCoder’s CONTEXT_MENU, behind its ⋯', async () => {
  const menus: [Status, string[]][] = [
    ['running', ['restart', 'delete', 'rename']],
    ['stopped', ['reset', 'delete', 'rename']],
    ['error', ['delete', 'rename']],
    ['provisioning', ['delete', 'rename']],
    ['starting', ['delete', 'rename']],
    ['stopping', ['rename']],
    ['deleting', ['delete']],
  ];
  const { env, menu, menuVerbs } = await envPopup({ environments: menus.map(([status]) => at(`lab-${status}`, status)) });

  for (const [status, verbs] of menus) {
    const { row, more } = env(`lab-${status}`);
    await row.hover();
    await more.click();
    await expect.element(menu).toHaveAttribute('role', 'menu');
    expect(menuVerbs(), status).toEqual(verbs);
    expect(textsOf(menu.getByRole('menuitem')), status).toEqual(verbs.map((verb) => WORDS[verb]));
    await userEvent.keyboard('{Escape}');
    await expect.element(menu).not.toBeInTheDocument();
  }

  const { more } = env('lab-running');
  await expect.element(more).toHaveAttribute('title', 'More Actions…');
  await expect.element(more).toHaveAccessibleName('More actions on lab-running');
  await expect.element(more).toHaveAttribute('aria-haspopup', 'menu');
});

test('opens under its ⋯ at the row’s right end, the row tinted and its buttons shown while it is open; its ⋯ again closes it, another row’s opens in its place', async () => {
  // Rows between the two: the first's open menu is three verbs tall, and covers the rows under it.
  const { env, menu, part, root } = await envPopup({ environments: [1, 2, 3, 4, 5, 6].map((n) => environment(`lab-${n}`)) });
  const [first, second] = [env('lab-1'), env('lab-6')];

  await first.row.hover();
  await first.more.click();
  await expect.element(menu).toBeVisible();
  near(boxOf(menu).right, boxOf(first.more).right);
  expectPlaced(boxOf(menu), boxOf(first.more), 4);
  await expect.element(first.more).toHaveAttribute('aria-expanded', 'true');
  await expect.element(first.row).toHaveClass('menu-on');

  // Away from the pointer, the row keeps its tint and its buttons.
  await part('title').hover();
  expect(getComputedStyle(first.row.element()).backgroundColor).not.toBe('rgba(0, 0, 0, 0)');
  expect(getComputedStyle(second.row.element()).backgroundColor).toBe('rgba(0, 0, 0, 0)');
  expect(boxOf(first.acts).width).toBeGreaterThan(0);

  // Its ⋯ again closes it.
  await first.row.hover();
  await first.more.click();
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(first.row).not.toHaveClass('menu-on');
  await expect.element(first.more).toHaveAttribute('aria-expanded', 'false');

  // Another row's ⋯ opens that row's in its place.
  await first.more.click();
  await expect.element(menu).toBeVisible();
  await second.row.hover();
  await second.more.click();
  await expect.element(second.row).toHaveClass('menu-on');
  expect(menu.elements()).toHaveLength(1);
  await expect.element(first.row).not.toHaveClass('menu-on');
  near(boxOf(menu).right, boxOf(second.more).right);
  expectPlaced(boxOf(menu), boxOf(second.more), 4);

  // A press elsewhere in the popup closes it, the popup staying open.
  await part('title').click();
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(root).toBeVisible();
});

test('a right-click opens it at the pointer, Shift+F10 and the menu key on one of the row’s buttons under the row; ↓ and ↑ move over its verbs; Esc closes it, the focus back where it came from', async () => {
  const { env, menu, menuItem, root } = await envPopup({ environments: [environment('lab-1'), environment('lab-2')] });
  const { row, button, more } = env('lab-2');

  const { left, top } = boxOf(row);
  await row.click({ button: 'right', position: { x: 60, y: 10 } });
  await expect.element(menu).toBeVisible();
  near(boxOf(menu).left, left + 60);
  expectPlaced(boxOf(menu), { top: top + 10, bottom: top + 10 }, 0);
  await expect.element(menuItem('restart')).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(root).toBeVisible();

  // Shift+F10 on its Stop: under the row, from its left.
  await focusOn(button('stop'));
  await userEvent.keyboard('{Shift>}{F10}{/Shift}');
  await expect.element(menu).toBeVisible();
  near(boxOf(menu).left, boxOf(row).left + 40);
  expectPlaced(boxOf(menu), { top: boxOf(row).bottom, bottom: boxOf(row).bottom }, 0);
  await expect.element(menuItem('restart')).toHaveFocus();
  await userEvent.keyboard('{ArrowDown}');
  await expect.element(menuItem('delete')).toHaveFocus();
  await userEvent.keyboard('{ArrowDown}');
  await expect.element(menuItem('rename')).toHaveFocus();
  await userEvent.keyboard('{ArrowDown}');
  await expect.element(menuItem('restart')).toHaveFocus();
  await userEvent.keyboard('{ArrowUp}');
  await expect.element(menuItem('rename')).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(button('stop')).toHaveFocus();
  await expect.element(root).toBeVisible();

  // The menu key on its ⋯.
  (more.element() as HTMLElement).focus();
  await userEvent.keyboard('{ContextMenu}');
  await expect.element(menu).toBeVisible();
  await expect.element(menuItem('restart')).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(more).toHaveFocus();
});

test('Restart asks first, KubeCoder’s question in the danger’s colour, the menu shrinking to the verb; Cancel and a press outside close both and send nothing', async () => {
  const send = vi.fn(taken);
  const { env, menu, menuItem, menuVerbs, question, root } = await envPopup({ environments: [environment('lab-1')], acts: { warnings: unwarned, send } });
  const { row, more } = env('lab-1');
  const ask = question('env.menu.restart');
  const asked = async () => {
    await row.hover();
    await more.click();
    await menuItem('restart').click();
    await expect.element(ask.root).toBeVisible();
  };

  await asked();
  await expect.element(ask.root).toHaveAttribute('role', 'dialog');
  await expect.element(ask.head).toHaveTextContent('Restart lab-1?');
  expect(textsOf(ask.lines)).toEqual([RESTART_TEXT]);
  await expect.element(ask.yes).toHaveTextContent('Restart');
  await expect.element(ask.yes).toHaveClass('btn-danger');
  await expect.element(ask.yes).toHaveAttribute('title', 'Restart lab-1');
  await expect.element(ask.cancel).toHaveFocus();
  // The menu is the verb alone, the question under it.
  expect(menuVerbs()).toEqual(['restart']);
  await expect.element(menuItem('restart')).toHaveClass('asking');
  expect(boxOf(ask.root).top).toBeGreaterThan(boxOf(menuItem('restart')).bottom);

  await ask.cancel.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(more).toHaveFocus();

  await asked();
  await ask.layer.click({ position: { x: 5, y: 5 } });
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(root).toBeVisible();
  expect(send).not.toHaveBeenCalled();
});

test('Esc drops the question alone, the menu whole again with the focus on its verb; Esc again closes the menu, the focus back on the ⋯; nothing is sent', async () => {
  const send = vi.fn(taken);
  const { env, menu, menuItem, menuVerbs, question, root } = await envPopup({ environments: [at('lab-1', 'stopped')], acts: { warnings: unwarned, send } });
  const { row, more } = env('lab-1');
  const ask = question('env.menu.delete');

  await row.hover();
  await more.click();
  await menuItem('delete').click();
  await expect.element(ask.cancel).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(ask.root).not.toBeInTheDocument();
  expect(menuVerbs()).toEqual(['reset', 'delete', 'rename']);
  await expect.element(menuItem('delete')).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(more).toHaveFocus();
  await expect.element(root).toBeVisible();
  expect(send).not.toHaveBeenCalled();
});

test('a refusal is a toast in KubeCoder’s words, the question standing', async () => {
  const write = held();
  const send = vi.fn(() => write.promise.then(() => ({ reason: 'the controller does not answer', detail: null })));
  const toasts = newToasts();
  const lab = environment('lab-1');
  const { env, menu, menuItem, menuVerbs, question, root } = await envPopup({ environments: [lab], acts: { warnings: unwarned, send } }, { toasts });
  const ask = question('env.menu.restart');

  await env('lab-1').row.hover();
  await env('lab-1').more.click();
  await menuItem('restart').click();
  await ask.yes.click();
  await expect.element(ask.yes).toBeDisabled();
  write.resolve();
  await expect.element(ask.yes).toBeEnabled();
  expect(toasts.showError.mock.calls).toEqual([['Could not restart lab-1 — the controller does not answer']]);
  expect(send.mock.calls).toEqual([['restart', lab]]);
  expect(menuVerbs()).toEqual(['restart']);
  await ask.cancel.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(root).toBeVisible();
  expect(send).toHaveBeenCalledTimes(1);
});

test('a verb pressed on an environment the fleet no longer holds, or one its state no longer offers, toasts and sends nothing', async () => {
  // The fleet the browser holds has moved on, its rows not drawn again yet.
  let fleet = [at('lab-1', 'stopped')];
  const acts = { fleetNow: () => ({ read: true, environments: fleet }) };
  const toasts = newToasts();
  const told = () => toasts.showError.mock.calls.map(([words]) => words as string);
  const dismissed = vi.fn();
  /** The popup on what the rows are drawn from, under the last toast told. */
  const on = (environments: FleetEnvironment[]) => (frame: PopupFrame) => (
    <>
      <EnvsOn environments={environments} acts={acts} {...frame} />
      <ToastStack>
        {told()
          .slice(-1)
          .map((message) => (
            <ToastComponent key={message} toast={{ id: message, type: 'error', message }} onRemove={dismissed} exposeInternals={false} data-toast-id={message} data-testid="toast" />
          ))}
      </ToastStack>
    </>
  );
  const { env, screen, menu, menuItem, menuVerbs, redrawWith } = await openedPopup(on([environment('lab-1')]), { toasts });
  const redraw = async () => {
    await redrawWith(on(fleet));
    await screen.getByTestId('toast').getByRole('button', { name: 'Close' }).click();
    await expect.poll(() => dismissed.mock.lastCall).toEqual([told().at(-1)]);
  };

  await env('lab-1').row.hover();
  await env('lab-1').more.click();
  await menuItem('restart').click();
  expect(told()).toEqual(['lab-1 is stopped now — Restart is no longer offered on it.']);
  // Its toast dismissed, the menu stands, its verbs the state's now: a press on a toast is none outside it.
  await redraw();
  expect(menuVerbs()).toEqual(['reset', 'delete', 'rename']);

  fleet = [];
  await menuItem('delete').click();
  expect(told().slice(1)).toEqual(['lab-1 is no longer in the fleet.']);
  await redraw();
  await expect.element(env('lab-1').row).not.toBeInTheDocument();
  await expect.element(menu).not.toBeInTheDocument();
});

test('on a phone a tap on the row off its buttons opens it at the row’s right end; on another row that one’s in its place, on the same row closes it; a tap on a row’s button closes it and acts', async () => {
  await page.viewport(390, 844);
  const send = vi.fn(taken);
  const labs = [environment('lab-1'), environment('lab-2')];
  const { env, menu, menuItem, question } = await envPopup({ environments: labs, acts: { warnings: unwarned, send } });
  const [first, second] = [env('lab-1'), env('lab-2')];
  await expect.element(first.row).toBeVisible();
  expect(first.more.query()).toBeNull();

  await first.name.click();
  await expect.element(menu).toBeVisible();
  near(boxOf(menu).right, Math.min(boxOf(first.row).right, innerWidth - 8 * PHONE_ZOOM));
  expectPlaced(boxOf(menu), boxOf(first.row), 4 * PHONE_ZOOM);
  await expect.element(first.row).toHaveClass('menu-on');

  await second.name.click({ position: { x: 5, y: 5 } });
  await expect.element(second.row).toHaveClass('menu-on');
  expect(menu.elements()).toHaveLength(1);
  await expect.element(first.row).not.toHaveClass('menu-on');
  await second.name.click({ position: { x: 5, y: 5 } });
  await expect.element(menu).not.toBeInTheDocument();

  // Its verbs take a tap, the question with them.
  const ask = question('env.menu.delete');
  await first.name.click();
  await menuItem('delete').click();
  await expect.element(ask.root).toBeVisible();
  await ask.cancel.click();
  await expect.element(menu).not.toBeInTheDocument();
  expect(send).not.toHaveBeenCalled();

  // A tap on a row's button with the menu open closes it and acts.
  await first.name.click();
  await expect.element(menu).toBeVisible();
  await first.button('stop').click();
  await expect.element(menu).not.toBeInTheDocument();
  await expect.poll(() => send.mock.calls).toEqual([['stop', labs[0]]]);
});

test('a press in the shell’s page closes it with its question, one on a toast there neither, and on a phone the popup stays', async () => {
  await page.viewport(390, 844);
  const { env, menu, menuItem, question, root } = await envPopup({ environments: [environment('lab-1')], acts: { warnings: unwarned } });
  const ask = question('env.menu.delete');
  const bar = barAround();
  for (const asked of [false, true]) {
    await env('lab-1').name.click();
    if (asked) await menuItem('delete').click();
    await expect.element(asked ? ask.root : menu).toBeVisible();
    await bar.press('Rain at noon');
    await expect.element(menu).toBeVisible();
    await bar.press('Chat');
    await expect.element(menu).not.toBeInTheDocument();
    await expect.element(ask.root).not.toBeInTheDocument();
    await expect.element(root).toBeVisible();
  }
  expect(bar.pressed).toEqual(['Rain at noon', 'Chat', 'Rain at noon', 'Chat']);
});
