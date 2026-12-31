/**
 * The signed-in person's avatar in the bar (F111) and the menu that it opens (F126): the name, the theme, the UI's
 * size, Profile and Sign out, and no more; at the handle step (F137) the token's name, with no palette colour, and no
 * Profile, in the top bar and in the head of a phone's home alike. What closes the menu is pilot-ui's menu.browser.test.tsx's, the
 * slider size-slider.browser.test.tsx's; the person as Core gives them, what Sign out does and where Profile leads are
 * tests/people/handle-step.spec.ts's, tests/shell/auth-gate.spec.ts's and tests/people/profile.spec.ts's.
 */

import { textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { describe, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { AvatarMenu } from '@/components/shell/avatar-menu';
import { HomeHead, TopBar } from '@/components/shell/bars';
import type { Self } from '@/hooks/use-self';
import { newcomer, person } from '@/testing/people';

/** The person's avatar in the bar, the top bar unless it is a phone's. */
async function avatarOf(self: Self, { phone = false } = {}) {
  if (phone) await page.viewport(390, 800);
  const onProfile = vi.fn();
  const onSignOut = vi.fn();
  const own = <AvatarMenu self={self} onProfile={onProfile} onSignOut={onSignOut} />;
  const screen = await render(phone ? <HomeHead menu={own} /> : <TopBar menu={own} />);
  const user = screen.getByTestId('app-shell.topbar.user');
  const menu = screen.getByTestId('app-shell.topbar.user.dropdown');
  return {
    user,
    avatar: user.css('.avatar'),
    userName: screen.getByTestId('app-shell.topbar.user.name'),
    menu,
    name: screen.getByTestId('shell.profile.name'),
    theme: screen.getByTestId('shell.profile.theme'),
    size: screen.getByTestId('shell.profile.size'),
    profile: screen.getByTestId('shell.profile.page'),
    signOut: screen.getByTestId('app-shell.topbar.user.logout'),
    onProfile,
    onSignOut,
  };
}

describe('The avatar', () => {
  test('has the person’s initials in their colour', async () => {
    // The palette's six colours, round again from the seventh slot.
    const { avatar, userName } = await avatarOf(person({ avatar_slot: 8 }));
    await expect.element(avatar).toHaveTextContent('AE');
    await expect.element(avatar).toHaveAttribute('title', 'Ada Example');
    await expect.element(avatar).toHaveAttribute('data-colour', '2');
    await expect.element(userName).toHaveTextContent('Ada Example');
  });

  test('at a first sign-in has the token’s name, without a palette colour', async () => {
    const { avatar, userName } = await avatarOf(newcomer({ name: 'Ben Newcomer', initials: 'BN' }));
    await expect.element(userName).toHaveTextContent('Ben Newcomer');
    await expect.element(avatar).toHaveTextContent('BN');
    await expect.element(avatar).not.toHaveAttribute('data-colour');
    await expect.element(avatar).toHaveStyle({ backgroundColor: 'rgba(0, 0, 0, 0.25)' });
  });

  test('reads Unknown User for a token with no name, a user icon in it', async () => {
    const { avatar, userName } = await avatarOf(newcomer({ name: null, initials: null }));
    await expect.element(userName).toHaveTextContent('Unknown User');
    await expect.element(avatar).toHaveAttribute('title', 'Unknown User');
    await expect.element(avatar.css('svg.icon')).toBeVisible();
  });
});

describe('The avatar’s menu', () => {
  test('has the name, the theme, the UI’s size, Profile and Sign out, and names no commit', async () => {
    const { user, menu, name, theme, size, signOut } = await avatarOf(person());
    expect(menu.query()).toBeNull();
    await user.click();
    await expect.element(menu).toBeVisible();
    await expect.element(name).toHaveTextContent('Ada Example');
    await expect.element(theme).toHaveValue('system');
    expect(textsOf(theme.css('option'))).toEqual(['System', 'Light', 'Dark']);
    await expect.element(size).toHaveAccessibleName('Size');
    expect(textsOf(menu.getByRole('menuitem'))).toEqual(['Profile', 'Sign out']);
    expect(menu.element().lastElementChild).toBe(signOut.element());
  });

  test('opens the profile page from Profile, and is closed then', async () => {
    const { user, menu, profile, onProfile, onSignOut } = await avatarOf(person());
    await user.click();
    await profile.click();
    expect(onProfile).toHaveBeenCalledOnce();
    expect(onSignOut).not.toHaveBeenCalled();
    await expect.element(menu).not.toBeInTheDocument();
  });

  test('shows the keyboard’s focus on a row in the page’s focus colour, not the bar’s white', async () => {
    const { user, profile } = await avatarOf(person());
    (user.element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    await expect.element(profile).toHaveFocus();
    await expect.element(profile).toHaveStyle({ outlineStyle: 'solid', outlineColor: cssColour('hsl(var(--ring))') });
    await userEvent.keyboard('{Escape}');
    await expect.element(user).toHaveFocus();
    await expect.element(user).toHaveStyle({ outlineStyle: 'solid', outlineColor: 'rgb(255, 255, 255)' });
  });

  test('stays open while the theme is chosen in it', async () => {
    const { user, menu, theme } = await avatarOf(person());
    await user.click();
    await theme.selectOptions('dark');
    await expect.element(theme).toHaveValue('dark');
    await expect.element(menu).toBeVisible();
  });

  test.each([
    { where: 'in the top bar', phone: false },
    { where: 'in the head of a phone’s home', phone: true },
  ])('works at the handle step, $where', async ({ phone }) => {
    const { user, menu, name, theme, signOut, onSignOut } = await avatarOf(newcomer({ name: 'Ada Lovelace' }), { phone });
    await user.click();
    await expect.element(name).toHaveTextContent('Ada Lovelace');
    expect(textsOf(menu.getByRole('menuitem'))).toEqual(['Sign out']);
    await theme.selectOptions('dark');
    await expect.element(document.documentElement).toHaveAttribute('data-theme', 'dark');
    expect(onSignOut).not.toHaveBeenCalled();
    await signOut.click();
    expect(onSignOut).toHaveBeenCalledOnce();
  });
});
