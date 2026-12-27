/**
 * The app's menu (F158.1; the profile's and a project's drop from their buttons with it): it takes the
 * focus on its first item, ↓ and ↑ moving it over the items and round their ends, and closes on a
 * press outside it, on Esc, the focus back on its button, and on its button.
 */

import { Archive, Flag, LogOut } from 'lucide-react';
import { describe, expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { Menu, MenuItem } from '@/components/shared/menu';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

async function drawn() {
  const screen = await mount(
    <div className="feed-head">
      <ShellKeys />
      <h1>Camping</h1>
      <Menu
        label="The project"
        testId="menu"
        trigger={({ open, toggle }) => (
          <button type="button" className="btn" aria-expanded={open} onClick={toggle}>
            More
          </button>
        )}
      >
        <MenuItem icon={LogOut} onSelect={() => undefined} testId="menu.leave">
          Leave
        </MenuItem>
        <MenuItem icon={Flag} onSelect={() => undefined} testId="menu.finish">
          Finish
        </MenuItem>
        <MenuItem icon={Archive} onSelect={() => undefined} testId="menu.archive">
          Archive
        </MenuItem>
      </Menu>
    </div>,
  );
  return { screen, button: screen.getByRole('button', { name: 'More' }), menu: screen.getByRole('menu', { name: 'The project' }) };
}

describe('A menu', () => {
  test('closes on a press outside it, on Esc and on its button', async () => {
    const { screen, button, menu } = await drawn();
    for (const close of [() => screen.getByText('Camping').click(), () => userEvent.keyboard('{Escape}'), () => button.click()]) {
      await button.click();
      await expect.element(menu).toBeVisible();
      await close();
      await expect.element(menu).not.toBeInTheDocument();
    }
  });

  test('takes the focus on its first item, ↓ and ↑ moving it over the items; Esc closes it, the focus back on its button', async () => {
    const { screen, button, menu } = await drawn();
    const item = (name: string) => screen.getByRole('menuitem', { name });
    (button.element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    await expect.element(item('Leave')).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}');
    await expect.element(item('Finish')).toHaveFocus();
    await userEvent.keyboard('{ArrowUp}{ArrowUp}');
    await expect.element(item('Archive')).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}');
    await expect.element(item('Leave')).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    await expect.element(menu).not.toBeInTheDocument();
    await expect.element(button).toHaveFocus();
  });
});
