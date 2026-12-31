/**
 * The top bar (F111), off a phone: at the narrow width the drawer's toggle first (F98.2), in the
 * bar's white, while the Projects screen shows; the logo on its tile and the name, the three
 * screens' tabs (F160.1, F175.1) and the gold bar's badges after it, and at its right the usage
 * ring (F196.1) and the signed-in person's avatar, which opens the profile menu (F126). Where the
 * bar is too short for the tabs and every badge, each badge shows its icon alone, its words in its
 * tooltip and popover ("Badges first", F175.1): the tabs, icons already, never give way, nor does
 * the ring. At the handle step it has no toggle, no tabs, no badge and no ring, and its menu no
 * Profile. The phone has none (F98.3): its home's head takes its
 * colours (F98.6).
 */

import { useLayoutEffect, useRef, type ReactNode, type RefObject } from 'react';
import { cssPx, hasSize, SizeObserver } from 'pilot-ui';
import { AgentsUsageRing } from '@/components/shell/agents-usage-ring';
import { DrawerToggle, type Drawer } from '@/components/shell/drawer';
import { GoldBadges } from '@/components/shell/gold-bar';
import { ProfileMenu } from '@/components/shell/profile-menu';
import { ScreenNav } from '@/components/shell/screen-nav';
import type { Condition } from '@/hooks/use-conditions';
import { useOverrule, type MakeOverrule } from '@/hooks/use-overrule';
import type { Screens } from '@/hooks/use-screens';
import { isPerson, type Self } from '@/hooks/use-self';

interface TopBarProps {
  self: Self | undefined;
  /** The project list's drawer, at the narrow width once the app is open; none otherwise. */
  drawer: Drawer | null;
  /** The screens' tabs, once the app is open; none before. */
  screens: Screens | null;
  /** What holds all work, none while the app is not open. */
  conditions: Condition[];
}

export function TopBar({ self, drawer, screens, conditions }: TopBarProps) {
  const overrule = useOverrule();
  return (
    <TopBarFrame
      toggle={drawer && <DrawerToggle drawer={drawer} />}
      tabs={screens && <ScreenNav screens={screens} />}
      conditions={conditions}
      onOverrule={overrule}
      ring={self && isPerson(self) && <AgentsUsageRing />}
      menu={self && <ProfileMenu self={self} />}
    />
  );
}

interface TopBarFrameProps {
  /** The drawer's toggle, while the bar has one. */
  toggle?: ReactNode;
  /** The screens' tabs. */
  tabs?: ReactNode;
  conditions: Condition[];
  onOverrule: MakeOverrule;
  /** The usage ring. */
  ring?: ReactNode;
  /** The avatar and its menu. */
  menu?: ReactNode;
}

/** The bar itself, around the parts of it that read for themselves. */
export function TopBarFrame({ toggle, tabs, conditions, onOverrule, ring, menu }: TopBarFrameProps) {
  const bar = useRef<HTMLElement>(null);
  useBadgesFirst(bar);
  return (
    <header ref={bar} className="topbar" data-testid="app-shell.topbar">
      {toggle}
      <div className="brand">
        <img className="logo" src="/logo.png" alt="" />
        Pilot
      </div>
      {tabs}
      <GoldBadges conditions={conditions} onOverrule={onOverrule} />
      <div className="spacer" />
      {ring}
      {menu}
    </header>
  );
}

/**
 * Stands the badges as their icons alone while the bar's last part, with their words, runs past
 * its end: measured with the words whenever the bar's width or its parts change, and where the bar has
 * no size, in a page that is hidden, as that is shown.
 */
function useBadgesFirst(bar: RefObject<HTMLElement | null>): void {
  useLayoutEffect(() => {
    const element = bar.current!;
    const badges = element.querySelector('.gold-badges')!;
    // React writes `className` only when it changes, so the class set here stays.
    const fit = () => {
      if (!hasSize(element)) return;
      badges.classList.remove('icons');
      const end = cssPx(element.getBoundingClientRect().right) - parseFloat(getComputedStyle(element).paddingRight);
      badges.classList.toggle('icons', cssPx(element.lastElementChild!.getBoundingClientRect().right) > end + 0.5);
    };
    // Its height stays as the badges change form, so an observer of the bar hears only its width, and
    // that it is shown.
    const resized = new SizeObserver(fit);
    resized.observe(element);
    const changed = new MutationObserver(fit);
    changed.observe(element, { childList: true, subtree: true, characterData: true });
    return () => {
      resized.disconnect();
      changed.disconnect();
    };
  }, [bar]);
}
