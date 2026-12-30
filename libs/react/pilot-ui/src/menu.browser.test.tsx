/**
 * A menu (F158.1): it takes the focus on its first item, ↓ and ↑ moving it over the items and round
 * their ends, and closes on a press outside it, on Esc, the focus back on its button, on its button and as
 * an item is chosen; a row of it that is a switch leaves it open; and its look in both themes.
 */

import { Archive, Flag, LogOut } from 'lucide-react';
import { describe, expect, test, vi } from 'vitest';
import { commands, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { Menu, MenuItem, MenuSwitch } from './menu';
import { boxOf } from './testing/boxes';
import { cssColour } from './testing/colours';

async function drawn() {
  const screen = await render(
    <div>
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

/** A menu of an item and a switch, its button opened. */
async function openedOn({ on = false, pending = false, theme = 'light' }: { on?: boolean; pending?: boolean; theme?: 'light' | 'dark' } = {}) {
  await commands.emulateMedia({ colorScheme: theme });
  const [chosen, turned] = [vi.fn(), vi.fn<(close: () => void) => void>()];
  const screen = await render(
    <div style={{ width: 400 }}>
      <Menu
        label="The camp"
        testId="menu"
        trigger={({ toggle }) => (
          <button type="button" className="btn" onClick={toggle}>
            More
          </button>
        )}
      >
        <MenuItem icon={Flag} onSelect={chosen} testId="menu.strike">
          Strike
        </MenuItem>
        <MenuSwitch icon={<Archive className="icon" />} on={on} pending={pending} title="Tells of rain" onPress={turned} testId="menu.alarm">
          Alarm
        </MenuSwitch>
      </Menu>
    </div>,
  );
  await screen.getByRole('button', { name: 'More' }).click();
  return { screen, chosen, turned, menu: screen.getByRole('menu'), strike: screen.getByTestId('menu.strike'), alarm: screen.getByTestId('menu.alarm') };
}

test('an item chosen closes the menu; a switch leaves it open, unless its press closes it', async () => {
  const { chosen, turned, menu, alarm, strike, screen } = await openedOn();
  await expect.element(alarm).toHaveAttribute('role', 'menuitemcheckbox');
  await alarm.click();
  await expect.element(menu).toBeVisible();
  turned.mockImplementation((close) => close());
  await alarm.click();
  await expect.element(menu).not.toBeInTheDocument();
  expect(turned).toHaveBeenCalledTimes(2);

  await screen.getByRole('button', { name: 'More' }).click();
  await strike.click();
  await expect.element(menu).not.toBeInTheDocument();
  expect(chosen).toHaveBeenCalledOnce();
});

describe.each(['light', 'dark'] as const)('In the %s theme', (theme) => {
  test('a menu stands under its button at the right on the page’s ground, the item under the mouse on the accent', async () => {
    const { screen, menu, strike, alarm } = await openedOn({ theme });
    await expect.element(menu).toHaveStyle({ backgroundColor: cssColour('hsl(var(--background))'), color: cssColour('hsl(var(--foreground))'), borderTopColor: cssColour('hsl(var(--border))') });
    const button = boxOf(screen.getByRole('button', { name: 'More' }));
    expect(boxOf(menu).top - button.bottom).toBeCloseTo(6, 0);
    expect(boxOf(menu).right).toBeCloseTo(boxOf(screen.css('.menu-anchor')).right, 0);
    await strike.hover();
    await expect.element(strike).toHaveStyle({ backgroundColor: cssColour('hsl(var(--accent))') });
    await expect.element(alarm).toHaveStyle({ backgroundColor: cssColour('transparent') });
  });

  test.each([
    { on: false, ground: '--muted-foreground) / 0.35', moved: 'none' },
    { on: true, ground: '--primary)', moved: 'matrix(1, 0, 0, 1, 14, 0)' },
  ])('its switch at the row’s end says $on by its track and its knob', async ({ on, ground, moved }) => {
    const { alarm } = await openedOn({ on, pending: on, theme });
    await expect.element(alarm).toHaveAttribute('aria-checked', String(on));
    expect(alarm.element().getAttribute('aria-disabled')).toBe(on ? 'true' : null);
    await expect.element(alarm.css('.track')).toHaveStyle({ backgroundColor: cssColour(`hsl(var(${ground})`), width: '32px' });
    await expect.element(alarm.css('.knob')).toHaveStyle({ transform: moved });
    expect(boxOf(alarm).right - boxOf(alarm.css('.track')).right).toBeCloseTo(10, 0);
  });
});
