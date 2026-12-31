/**
 * The signed-in person's avatar and the menu that it opens (F126): their name, the theme, the UI's size and Sign
 * out. It works at the handle step too, so that a person can leave before they choose.
 */

import { LogOut } from 'lucide-react';
import { Avatar, Menu, MenuItem, THEMES, useSetting, type Theme } from 'pilot-ui';
import { SizeSlider } from '@/components/shell/size-slider';
import type { Self } from '@/hooks/use-self';
import { THEME } from '@/lib/look';

const THEME_LABELS: Record<Theme, string> = { system: 'System', light: 'Light', dark: 'Dark' };

interface AvatarMenuProps {
  self: Self;
  onSignOut: () => void;
}

export function AvatarMenu({ self, onSignOut }: AvatarMenuProps) {
  const [theme, chooseTheme] = useSetting(THEME);
  const name = self.name ?? 'Unknown User';
  return (
    <Menu
      label="Profile"
      testId="app-shell.topbar.user.dropdown"
      trigger={({ open, toggle }) => (
        <button
          type="button"
          className="avatar-btn"
          aria-label={name}
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={toggle}
          data-testid="app-shell.topbar.user"
        >
          <Avatar who={{ name, initials: self.initials, slot: self.avatar_slot }} />
          <span className="sr-only" data-testid="app-shell.topbar.user.name">
            {name}
          </span>
        </button>
      )}
    >
      <div className="menu-name" data-testid="shell.profile.name">
        {name}
      </div>
      <label className="menu-field">
        Theme
        <select value={theme} onChange={(event) => chooseTheme(event.target.value as Theme)} data-testid="shell.profile.theme">
          {THEMES.map((option) => (
            <option key={option} value={option}>
              {THEME_LABELS[option]}
            </option>
          ))}
        </select>
      </label>
      <SizeSlider />
      <hr className="menu-rule" />
      <MenuItem icon={LogOut} onSelect={onSignOut} testId="app-shell.topbar.user.logout">
        Sign out
      </MenuItem>
    </Menu>
  );
}
