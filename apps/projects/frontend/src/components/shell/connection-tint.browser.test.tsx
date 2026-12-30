/**
 * The tint of a dropped connection (connection-tint.tsx; F149) over what is open: it takes every
 * press, and an open dialog and an open menu stand as they stood once it lifts.
 */

import { useState } from 'react';
import { expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { Tint } from '@/components/shell/connection-tint';
import { KeysList } from '@/components/shell/keys-list';
import { AvatarMenu } from '@/components/shell/profile-menu';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { person } from '@/testing/people';
import { ShellKeys } from '@/testing/shell-keys';

/** Beside the dialog and the menu alike, in the window's corner. */
const BESIDE = { x: 4, y: 4 };

/** The test id of what a press at the place lands on. */
const landsOn = ({ x, y }: { x: number; y: number }) => document.elementFromPoint(x, y)?.closest('[data-testid]')?.getAttribute('data-testid');

/** The keys list as the shell opens and closes it, a modal dialog, under the tint while the page is `down`. */
function Keys({ down }: { down: boolean }) {
  const [open, setOpen] = useState(true);
  return (
    <>
      <ShellKeys />
      {open && <KeysList onClose={() => setOpen(false)} />}
      {down && <Tint retrying />}
    </>
  );
}

test('it takes every press over an open dialog, in it and beside it, and the dialog stands as it stood', async () => {
  const screen = await mount(<Keys down={false} />);
  const keys = screen.getByTestId('shell.keys');
  await expect.element(keys).toBeVisible();
  const { left, top } = boxOf(keys);

  await screen.rerender(<Keys down />);
  const tint = screen.getByTestId('shell.connection');
  await expect.element(tint).toHaveTextContent('Retrying…');
  for (const position of [{ x: left + 4, y: top + 4 }, BESIDE]) {
    expect(landsOn(position)).toBe('shell.connection');
    await tint.click({ position });
  }
  await expect.element(keys).toBeVisible();

  await screen.rerender(<Keys down={false} />);
  await expect.element(tint).not.toBeInTheDocument();
  await expect.element(keys).toBeVisible();
  await userEvent.keyboard('{Escape}');
  await expect.element(keys).not.toBeInTheDocument();
});

test('it takes a press over an open menu, which stands as it stood', async () => {
  const menuUnder = (down: boolean) => (
    <>
      <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
        <AvatarMenu self={person()} onProfile={vi.fn()} onSignOut={vi.fn()} />
      </div>
      {down && <Tint retrying />}
    </>
  );
  const screen = await mount(menuUnder(false));
  await screen.getByTestId('app-shell.topbar.user').click();
  const menu = screen.getByTestId('app-shell.topbar.user.dropdown');
  await expect.element(menu).toBeVisible();

  await screen.rerender(menuUnder(true));
  const tint = screen.getByTestId('shell.connection');
  expect(landsOn(BESIDE)).toBe('shell.connection');
  await tint.click({ position: BESIDE });
  await expect.element(menu).toBeVisible();

  await screen.rerender(menuUnder(false));
  await expect.element(tint).not.toBeInTheDocument();
  await expect.element(menu).toBeVisible();
});
