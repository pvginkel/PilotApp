/**
 * The tint of a dropped connection (connection-tint.tsx; F149) over what is open: it takes every
 * press, and an open dialog and an open menu stand as they stood once it lifts.
 */

import { useState } from 'react';
import { Tent } from 'lucide-react';
import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { Dialog, Menu, MenuItem } from 'pilot-ui';
import { Tint } from '@/components/shell/connection-tint';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';

/** Beside the dialog and the menu alike, in the window's corner. */
const BESIDE = { x: 4, y: 4 };

/** The test id of what a press at the place lands on. */
const landsOn = ({ x, y }: { x: number; y: number }) => document.elementFromPoint(x, y)?.closest('[data-testid]')?.getAttribute('data-testid');

/** A modal dialog, under the tint while the page is `down`. */
function Asked({ down }: { down: boolean }) {
  const [open, setOpen] = useState(true);
  return (
    <>
      {open && (
        <Dialog title="Break the camp?" onClose={() => setOpen(false)} testId="dialog">
          <p>The tents are still wet.</p>
        </Dialog>
      )}
      {down && <Tint retrying />}
    </>
  );
}

test('it takes every press over an open dialog, in it and beside it, and the dialog stands as it stood', async () => {
  const screen = await mount(<Asked down={false} />);
  const dialog = screen.getByTestId('dialog');
  await expect.element(dialog).toBeVisible();
  const { left, top } = boxOf(dialog);

  await screen.rerender(<Asked down />);
  const tint = screen.getByTestId('shell.connection');
  await expect.element(tint).toHaveTextContent('Retrying…');
  for (const position of [{ x: left + 4, y: top + 4 }, BESIDE]) {
    expect(landsOn(position)).toBe('shell.connection');
    await tint.click({ position });
  }
  await expect.element(dialog).toBeVisible();

  await screen.rerender(<Asked down={false} />);
  await expect.element(tint).not.toBeInTheDocument();
  await expect.element(dialog).toBeVisible();
  await userEvent.keyboard('{Escape}');
  await expect.element(dialog).not.toBeInTheDocument();
});

test('it takes a press over an open menu, which stands as it stood', async () => {
  const menuUnder = (down: boolean) => (
    <>
      <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
        <Menu
          label="Camp"
          testId="menu"
          trigger={({ toggle }) => (
            <button type="button" onClick={toggle} data-testid="opens">
              Camp
            </button>
          )}
        >
          <MenuItem icon={Tent} onSelect={() => undefined} testId="menu.break">
            Break it
          </MenuItem>
        </Menu>
      </div>
      {down && <Tint retrying />}
    </>
  );
  const screen = await mount(menuUnder(false));
  await screen.getByTestId('opens').click();
  const menu = screen.getByTestId('menu');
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
