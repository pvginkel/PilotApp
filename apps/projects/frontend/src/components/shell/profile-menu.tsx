/**
 * The profile menu (F126), opened from the signed-in person's avatar: off a phone in the top bar,
 * on a phone in the home's head, its Profile opening over the home. The template's user dropdown in the mockup's avatar, as
 * FieldnotesApp has it: the name, the theme, the UI's size, Profile and Sign out, under the template's test ids,
 * which its sign-in specs look for. At the handle step it has no Profile. A person's Sign out
 * removes this browser's subscription first (F146.3); at the handle step there is none. Its foot
 * is the short hash of the commit the page is built from.
 */

import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { LogOut, UserRound } from 'lucide-react';
import { Avatar } from '@/components/shared/avatar';
import { Menu, MenuItem } from '@/components/shared/menu';
import { useAuthContext } from '@/contexts/auth-context';
import { useSignOut } from '@/hooks/use-device-notifications';
import { usePhone } from '@/hooks/use-phone';
import { OVER_HOME } from '@/hooks/use-phone-home';
import { isPerson, type Self } from '@/hooks/use-self';
import { THEMES, type Theme } from '@/lib/browser-state';
import { useTheme } from '@/lib/theme';
import { SIZES, useSize } from '@/lib/zoom';

const THEME_LABELS: Record<Theme, string> = { system: 'System', light: 'Light', dark: 'Dark' };

const COMMIT = import.meta.env.VITE_BUILD_COMMIT.slice(0, 7);

export function ProfileMenu({ self }: { self: Self }) {
  const { logout } = useAuthContext();
  const signOut = useSignOut();
  const navigate = useNavigate();
  const phone = usePhone();
  return (
    <AvatarMenu
      self={self}
      onProfile={() => navigate({ to: '/profile', state: phone ? OVER_HOME : undefined })}
      onSignOut={isPerson(self) ? signOut : logout}
    />
  );
}

interface AvatarMenuProps {
  self: Self;
  /** Opens the profile page. */
  onProfile: () => void;
  onSignOut: () => void;
}

/** The avatar and the menu it opens. */
export function AvatarMenu({ self, onProfile, onSignOut }: AvatarMenuProps) {
  const [theme, chooseTheme] = useTheme();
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
        <select
          value={theme}
          onChange={(event) => chooseTheme(event.target.value as Theme)}
          data-testid="shell.profile.theme"
        >
          {THEMES.map((option) => (
            <option key={option} value={option}>
              {THEME_LABELS[option]}
            </option>
          ))}
        </select>
      </label>
      <SizeSlider />
      <hr className="menu-rule" />
      {isPerson(self) && (
        <MenuItem icon={UserRound} onSelect={onProfile} testId="shell.profile.page">
          Profile
        </MenuItem>
      )}
      <MenuItem icon={LogOut} onSelect={onSignOut} testId="app-shell.topbar.user.logout">
        Sign out
      </MenuItem>
      <div className="menu-foot" data-testid="shell.profile.version">
        {COMMIT}
      </div>
    </Menu>
  );
}

/**
 * The UI's size (src/lib/zoom.ts): a slider between a small A and a large one, its one thumb at the
 * page's step, its track filled in the primary up to the thumb's middle. A tap and the arrows zoom
 * the page at once; a drag moves the thumb alone and zooms the page once let go, so that the page
 * does not scale under the pointer.
 */
export function SizeSlider() {
  const [size, choose] = useSize();
  /** The step a drag holds the thumb at, before it is let go. */
  const [held, setHeld] = useState<number | null>(null);
  const range = useRef<HTMLInputElement>(null);
  // React's onChange is the input's `input`, a drag's every move; the page zooms on its `change`.
  useEffect(() => {
    const input = range.current!;
    const letGo = () => {
      choose(Number(input.value));
      setHeld(null);
    };
    input.addEventListener('change', letGo);
    return () => input.removeEventListener('change', letGo);
  }, [choose]);
  const step = held ?? size;
  return (
    <label className="menu-field">
      Size
      <span className="size-steps">
        <span className="size-a small" aria-hidden>
          A
        </span>
        <input
          ref={range}
          type="range"
          className="size-range"
          min={0}
          max={SIZES.length - 1}
          step={1}
          value={step}
          onChange={(event) => setHeld(Number(event.target.value))}
          aria-label="Size"
          aria-valuetext={`${Math.round(SIZES[step] * 100)}%`}
          style={{ '--fill': `calc(8px + (100% - 16px) * ${step / (SIZES.length - 1)})` } as CSSProperties}
          data-testid="shell.profile.size"
        />
        <span className="size-a large" aria-hidden>
          A
        </span>
      </span>
    </label>
  );
}
