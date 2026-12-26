/**
 * Rename in the Environments popup (F177.7, F177.11, F177.12): the menu's Rename, in every state but
 * deleting, puts the name's field in its row, filled with the current name and selected, KubeCoder's
 * prompt under it; Enter or leaving the field renames, the value as typed, Esc does not; a refusal
 * is a toast, and so is a Rename of an environment the fleet no longer holds, or one deleting now,
 * which sends nothing. That the rename reaches KubeCoder and the new name the rows, the picker and
 * the pick line is tests/chats/popup-rename.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { Refusal } from '@/hooks/use-env-acts';
import type { FleetEnvironment } from '@/lib/fleet';
import { envPopup } from '@/testing/env-popup';
import { environment } from '@/testing/fleet';
import { newToasts } from '@/testing/mount';

const PROMPT = 'The name this environment is shown under. Leave it empty to clear the name and fall back to the env-id.';

/** The popup on two environments, the second named, by that one's row, and its renames, taken unless `refusal` says why not. */
async function renamable({ refusal = null, over = {} }: { refusal?: Refusal | null; over?: Partial<FleetEnvironment> } = {}) {
  const lab = environment('lab-2', { name: 'Named', ...over });
  const rename = vi.fn(() => Promise.resolve(refusal));
  const toasts = newToasts();
  const { env, redraw, ...popup } = await envPopup({ environments: [environment('lab-1'), lab], acts: { rename } }, { toasts });
  const row = env('lab-2');
  return {
    ...popup,
    ...row,
    lab,
    rename,
    toasts,
    /** Its row as the fleet has it next. */
    becomes: (next: Partial<FleetEnvironment>) => redraw({ environments: [environment('lab-1'), { ...lab, ...next }] }),
    /** The menu's Rename, by its ⋯. */
    renames: async () => {
      await row.row.hover();
      await row.more.click();
      await popup.menuItem('rename').click();
    },
  };
}

test('the menu’s Rename puts the name’s field in the row, filled and selected, KubeCoder’s prompt under it; Enter renames, the focus on the row’s ⋯', async () => {
  const { row, name, acts, more, field, prompt, menu, menuItem, menuVerbs, lab, rename, becomes } = await renamable();

  await row.hover();
  await more.click();
  expect(menuVerbs()).toEqual(['restart', 'delete', 'rename']);
  await expect.element(menuItem('rename')).toHaveTextContent('Rename');
  await menuItem('rename').click();
  await expect.element(menu).not.toBeInTheDocument();

  await expect.element(field).toHaveFocus();
  await expect.element(field).toHaveValue('Named');
  await expect.element(field).toHaveAccessibleName('Rename Named');
  const { selectionStart, selectionEnd } = field.element() as HTMLInputElement;
  expect([selectionStart, selectionEnd]).toEqual([0, 'Named'.length]);
  await expect.element(prompt).toHaveTextContent(PROMPT);
  await expect.element(row).toHaveClass('renaming');
  expect(name.query()).toBeNull();
  expect(acts.query()).toBeNull();

  await field.fill('Named-2');
  await userEvent.keyboard('{Enter}');
  await expect.element(field).not.toBeInTheDocument();
  expect(rename.mock.calls).toEqual([[lab, 'Named-2']]);
  await expect.element(more).toHaveFocus();
  await becomes({ name: 'Named-2' });
  await expect.element(name).toHaveTextContent('Named-2');
});

test('Esc does not rename, the focus on the ⋯; leaving the field renames; the value goes as typed', async () => {
  const { root, part, name, more, field, menuItem, lab, rename, renames } = await renamable();

  await renames();
  await field.fill('Not this one');
  await userEvent.keyboard('{Escape}');
  await expect.element(field).not.toBeInTheDocument();
  await expect.element(root).toBeVisible();
  await expect.element(more).toHaveFocus();
  await expect.element(name).toHaveTextContent('Named');
  expect(rename).not.toHaveBeenCalled();

  await userEvent.keyboard('{ContextMenu}');
  await menuItem('rename').click();
  await field.fill('  Named-left  ');
  await part('title').click();
  await expect.element(field).not.toBeInTheDocument();
  expect(rename.mock.calls).toEqual([[lab, '  Named-left  ']]);
});

test('an empty name is sent as typed; with none the row shows the id in mono, its field empty; a stopping row has its menu, Rename alone', async () => {
  const { name, state, field, menuVerbs, row, more, menuItem, lab, rename, renames, becomes } = await renamable();

  await renames();
  await field.fill('');
  await userEvent.keyboard('{Enter}');
  await expect.element(field).not.toBeInTheDocument();
  expect(rename.mock.calls).toEqual([[lab, '']]);
  await becomes({ name: null });
  await expect.element(name).toHaveTextContent('lab-2');
  await expect.element(name).toHaveClass('mono');

  await renames();
  await expect.element(field).toHaveValue('');
  await userEvent.keyboard('{Escape}');

  await becomes({ name: null, status: 'stopping' });
  await expect.element(state).toHaveAttribute('data-icon', 'stop-circle');
  await row.hover();
  await more.click();
  expect(menuVerbs()).toEqual(['rename']);
  await menuItem('rename').click();
  await expect.element(field).toHaveFocus();
});

test('a refusal is a toast in KubeCoder’s words: “Could not rename <name> — display name is already in use by another environment”', async () => {
  const reason = 'display name is already in use by another environment';
  const { name, field, toasts, renames } = await renamable({ refusal: { reason, detail: null } });

  await renames();
  await field.fill('TAKEN');
  await userEvent.keyboard('{Enter}');
  await expect.poll(() => toasts.showError.mock.calls).toEqual([[`Could not rename Named — ${reason}`]]);
  await expect.element(name).toHaveTextContent('Named');
});

test('a Rename of an environment the fleet no longer holds, or one deleting now, toasts and sends nothing', async () => {
  const [first, second] = [environment('lab-1'), environment('lab-2')];
  // The fleet the browser holds, which moves on before its rows are drawn again.
  let fleet = [first, second];
  const toasts = newToasts();
  const popup = await envPopup({ environments: fleet, acts: { fleetNow: () => ({ read: true, environments: fleet }) } }, { toasts });
  const [deleting, gone] = [popup.env('lab-1'), popup.env('lab-2')];

  await deleting.row.hover();
  await deleting.more.click();
  await popup.menuItem('rename').click();
  await deleting.field.fill('Never sent');
  fleet = [{ ...first, status: 'deleting' }, second];
  await userEvent.keyboard('{Enter}');
  expect(toasts.showError.mock.calls).toEqual([['lab-1 is deleting now — Rename is no longer offered on it.']]);
  await popup.redraw({ environments: fleet });

  await gone.row.hover();
  await gone.more.click();
  await expect.element(popup.menuItem('rename')).toBeVisible();
  fleet = [fleet[0]];
  await popup.menuItem('rename').click();
  expect(toasts.showError.mock.calls.slice(1)).toEqual([['lab-2 is no longer in the fleet.']]);
  await popup.redraw({ environments: fleet });
  await expect.element(gone.row).not.toBeInTheDocument();
  expect(gone.field.query()).toBeNull();
});
