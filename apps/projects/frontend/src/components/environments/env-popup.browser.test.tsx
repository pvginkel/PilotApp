/**
 * A row of the Environments popup (F177.4): one line, its state's icon in the state's colour, its
 * name, or its id in mono where it has none, and a managed one's "M" at its end; and the question under a
 * row's button, which goes with the list as Create's view takes its place. Which rows its two
 * lists hold is env-list.test.ts's, a row's tooltip env-row.test.ts's, its buttons
 * env-buttons.browser.test.tsx's and its menu env-menu.browser.test.tsx's; that the rows are the
 * fleet's and follow it live is tests/chats/popup.spec.ts's.
 */

import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { FleetEnvironment } from '@/lib/fleet';
import { boxOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { envPopup } from '@/testing/env-popup';
import { environment } from '@/testing/fleet';

const OUTDATED: FleetEnvironment['issues'] = [{ severity: 'warning', title: 'Its worker is outdated', detail: null, time: null }];

test('a row: one line, the state’s icon, the name or the id in mono, a managed one’s M at its end', async () => {
  // Each with its icon, KubeCoder's codicon, and its colour; a warning keeps a stopped one on the default list.
  const icons: [string, Partial<FleetEnvironment>, string, string][] = [
    ['provisioning', { status: 'provisioning' }, 'tools', 'blue'],
    ['starting', { status: 'starting' }, 'play-circle', 'blue'],
    ['running', { status: 'running' }, 'vm-running', 'green'],
    ['stopping', { status: 'stopping' }, 'stop-circle', 'blue'],
    ['deleting', { status: 'deleting' }, 'trash', 'blue'],
    ['error', { status: 'error' }, 'error', 'red'],
    ['warned', { status: 'running', issues: OUTDATED }, 'warning', 'yellow'],
    ['stopped', { status: 'stopped', issues: OUTDATED }, 'vm-outline', 'grey'],
  ];
  const { env, menu, root } = await envPopup({
    environments: [
      ...icons.map(([id, over]) => environment(id, over)),
      environment('unnamed', { name: null }),
      environment('managed', { status: 'error', managed_by: 'pilot' }),
    ],
  });
  for (const [id, , icon, tone] of icons) {
    await expect.element(env(id).state).toHaveAttribute('data-icon', icon);
    await expect.element(env(id).state).toHaveClass(tone);
  }

  const { row, name, badge } = env('running');
  expect(boxOf(row).height).toBe(28);
  await expect.element(name).toHaveTextContent('running');
  await expect.element(name).not.toHaveClass('mono');
  expect(badge.query()).toBeNull();
  await expect.element(env('unnamed').name).toHaveTextContent('unnamed');
  await expect.element(env('unnamed').name).toHaveClass('mono');

  // The managed one's "M", untinted, at the row's end, its tooltip the client.
  const managed = env('managed');
  await expect.element(managed.badge).toHaveTextContent('M');
  await expect.element(managed.badge).toHaveAttribute('title', 'Managed by pilot');
  expect(Math.round(boxOf(managed.row).right - boxOf(managed.badge).right)).toBe(4);

  // No row is selected: none takes the focus, a press on one does nothing, and the popup stays.
  await expect.element(row).not.toHaveAttribute('tabindex');
  await row.click();
  expect(document.activeElement).not.toBe(row.element());
  expect(menu.query()).toBeNull();
  await expect.element(root).toBeVisible();
});

test('the question under a row’s button goes as Create’s view takes the list’s place, and not as the page is hidden', async () => {
  const { env, question, part } = await envPopup({
    environments: [environment('lab-1', { status: 'starting' })],
    acts: { warnings: () => Promise.resolve([]) },
    create: () => <p>A new environment</p>,
  });
  const { row, button } = env('lab-1');
  const ask = question('env.kill');
  await row.hover();
  await button('kill').click();
  await expect.element(ask.root).toBeVisible();

  await hidePage();
  await showPage();
  await expect.element(ask.root).toBeVisible();

  // By the keyboard, since the question's layer takes a press.
  (part('plus').element() as HTMLElement).focus();
  await userEvent.keyboard('{Enter}');
  await expect.element(part('body')).not.toBeVisible();
  await expect.element(ask.root).not.toBeInTheDocument();
});
