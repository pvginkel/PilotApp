/**
 * The signed-in person in the top bar (F111), right of the logo and the name, and the profile menu
 * their avatar opens (F126), which ends in the commit the page is built from; at the handle step
 * (F137) the token's name, with no palette colour, and no Profile in the menu, in the top bar and in
 * a phone's head alike. What closes the menu is src/components/shared/menu.browser.test.tsx's; the
 * person as the API gives them, and Sign out's request, are tests/infrastructure/auth/auth.spec.ts's,
 * tests/people/handle-step.spec.ts's and profile.spec.ts's; that the commit is the one the tree
 * stands on, build-commit.test.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { HomeHeadFrame } from '@/components/shell/home-head';
import { AvatarMenu } from '@/components/shell/profile-menu';
import { TopBarFrame } from '@/components/shell/top-bar';
import type { Self } from '@/hooks/use-self';
import { textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';
import { newcomer, person } from '@/testing/people';

/** The head a person's avatar stands in, the top bar's unless it is a phone's, by the parts that show them. */
async function headOf(self: Self, { phone = false } = {}) {
  if (phone) await page.viewport(390, 800);
  const [onProfile, onSignOut] = [vi.fn(), vi.fn()];
  const own = <AvatarMenu self={self} onProfile={onProfile} onSignOut={onSignOut} />;
  const none = () => Promise.reject(new Error('An overrule was made'));
  const screen = await mount(phone ? <HomeHeadFrame menu={own} /> : <TopBarFrame conditions={[]} onOverrule={none} menu={own} />);
  const user = screen.getByTestId('app-shell.topbar.user');
  const menu = screen.getByTestId('app-shell.topbar.user.dropdown');
  return {
    brand: screen.css('.brand'),
    user,
    avatar: user.css('.avatar'),
    userName: screen.getByTestId('app-shell.topbar.user.name'),
    menu,
    name: screen.getByTestId('shell.profile.name'),
    theme: screen.getByTestId('shell.profile.theme'),
    size: screen.getByTestId('shell.profile.size'),
    rows: menu.getByRole('menuitem'),
    profile: screen.getByTestId('shell.profile.page'),
    signOut: screen.getByTestId('app-shell.topbar.user.logout'),
    version: screen.getByTestId('shell.profile.version'),
    onProfile,
    onSignOut,
  };
}

describe('The top bar', () => {
  test('shows the logo on its tile, the name and the signed-in person in their colour', async () => {
    // The palette's six colours, round again from the seventh slot.
    const { brand, avatar, userName } = await headOf(person({ avatar_slot: 8 }));
    await expect.element(brand).toHaveTextContent('Pilot');
    const logo = brand.css('img.logo');
    await expect.element(logo).toHaveAttribute('src', '/logo.png');
    // Three times the bar's 32px: the 96px render, served under the logo's name (vite-icons.ts).
    await expect.poll(() => (logo.element() as HTMLImageElement).naturalWidth).toBe(96);
    await expect.element(avatar).toHaveTextContent('AE');
    await expect.element(avatar).toHaveAttribute('title', 'Ada Example');
    await expect.element(avatar).toHaveAttribute('data-colour', '2');
    await expect.element(userName).toHaveTextContent('Ada Example');
  });

  test('at a first sign-in shows the token’s name, without a palette colour', async () => {
    const { avatar, userName } = await headOf(newcomer({ name: 'Ben Newcomer', initials: 'BN' }));
    await expect.element(userName).toHaveTextContent('Ben Newcomer');
    await expect.element(avatar).toHaveTextContent('BN');
    await expect.element(avatar).not.toHaveAttribute('data-colour');
    await expect.element(avatar).toHaveStyle({ backgroundColor: 'rgba(0, 0, 0, 0.25)' });
  });

  test('reads Unknown User for a token with no name, a user icon in the avatar', async () => {
    const { avatar, userName } = await headOf(newcomer({ name: null, initials: null }));
    await expect.element(userName).toHaveTextContent('Unknown User');
    await expect.element(avatar).toHaveAttribute('title', 'Unknown User');
    await expect.element(avatar.css('svg.icon')).toBeVisible();
  });
});

describe('The profile menu', () => {
  test('opens from the avatar: the name, the theme, the UI’s size, Profile and Sign out', async () => {
    const { user, menu, name, theme, size, rows } = await headOf(person());
    expect(menu.query()).toBeNull();
    await user.click();
    await expect.element(menu).toBeVisible();
    await expect.element(name).toHaveTextContent('Ada Example');
    await expect.element(theme).toHaveValue('system');
    expect(textsOf(theme.css('option'))).toEqual(['System', 'Light', 'Dark']);
    await expect.element(size).toHaveAccessibleName('Size');
    expect(textsOf(rows)).toEqual(['Profile', 'Sign out']);
  });

  test('ends in the short hash of the commit the page is built from, in extra-small muted type', async () => {
    const { user, menu, theme, version } = await headOf(person());
    await user.click();
    const commit = import.meta.env.VITE_BUILD_COMMIT;
    expect(commit).toMatch(/^[0-9a-f]{40}$/);
    await expect.element(version).toHaveTextContent(commit.slice(0, 7));
    expect(menu.element().lastElementChild).toBe(version.element());
    await expect.element(version).toHaveStyle({ fontSize: '12px' });
    const field = theme.element().parentElement!;
    expect(getComputedStyle(version.element()).color).toBe(getComputedStyle(field).color);
  });

  test('shows the keyboard’s focus on a row in the app’s focus colour, not the bar’s white', async () => {
    const { user, profile, signOut } = await headOf(person());
    (user.element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    await expect.element(profile).toHaveFocus();
    const ring = cssColour('hsl(var(--ring))');
    await expect.element(profile).toHaveStyle({ outlineStyle: 'solid' });
    expect(getComputedStyle(profile.element()).outlineColor).toBe(ring);
    await userEvent.keyboard('{ArrowDown}');
    await expect.element(signOut).toHaveFocus();
    expect(getComputedStyle(signOut.element()).outlineColor).toBe(ring);
  });

  test('stays open while the theme is chosen in it', async () => {
    const { user, menu, theme } = await headOf(person());
    await user.click();
    await theme.selectOptions('dark');
    await expect.element(theme).toHaveValue('dark');
    await expect.element(menu).toBeVisible();
  });

  for (const { where, phone } of [
    { where: 'in the top bar', phone: false },
    { where: 'in the home’s head on a phone', phone: true },
  ]) {
    test(`works at the handle step, ${where}: the name, the theme and Sign out, no Profile`, async () => {
      const { user, name, theme, rows, signOut, onProfile, onSignOut } = await headOf(newcomer({ name: 'Ada Lovelace' }), { phone });
      await user.click();
      await expect.element(name).toHaveTextContent('Ada Lovelace');
      await expect.element(theme).toBeVisible();
      expect(textsOf(rows)).toEqual(['Sign out']);
      await theme.selectOptions('dark');
      await expect.element(document.documentElement).toHaveAttribute('data-theme', 'dark');
      expect(onSignOut).not.toHaveBeenCalled();
      await signOut.click();
      expect(onSignOut).toHaveBeenCalledOnce();
      expect(onProfile).not.toHaveBeenCalled();
    });
  }
});
