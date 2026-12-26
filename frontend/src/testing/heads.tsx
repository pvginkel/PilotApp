/**
 * The two heads the signed-in person's usage and menu stand in, whole: the top bar off a phone (F111)
 * and the home's head on one (F98.6), their parts that read for themselves drawn on what a test gives
 * them, and the week's usage, invented.
 */

import { DrawerButton, type Drawer } from '@/components/shell/drawer';
import { HomeHeadFrame } from '@/components/shell/home-head';
import { AvatarMenu } from '@/components/shell/profile-menu';
import { ScreenTabs } from '@/components/shell/screen-nav';
import { TopBarFrame } from '@/components/shell/top-bar';
import { UsageButton } from '@/components/shell/usage-ring';
import type { Condition } from '@/hooks/use-conditions';
import { useScreens } from '@/hooks/use-screens';
import type { Usage } from '@/hooks/use-usage';
import { person } from '@/testing/people';

/** One of the plan's limits, the week's unless its fields make it another: 62 %, reset on Friday 23 October 2026 at 10:00 in Amsterdam. */
export const usageLimit = (over: Partial<Usage['limits'][number]> = {}): Usage['limits'][number] => ({
  kind: 'week',
  name: null,
  model: null,
  share: 0.62,
  resets_at: '2026-10-23T08:00:00Z',
  ...over,
});

/** The week's usage at 62 %, with the week's limit and two products, nothing to pre-approve, each test's own fields over it. */
export const usageOf = (over: Partial<Usage> = {}): Usage => ({
  share: 0.62,
  stops_at: 0.9,
  as_of: null,
  limits: [usageLimit()],
  products: [
    { name: 'Workbench', share: 0.7 },
    { name: 'Sketchpad', share: 0.3 },
  ],
  ahead: null,
  ...over,
});

const nothing = () => undefined;

interface HeadProps {
  /** The week's usage; undefined as before it is read. */
  usage?: Usage;
  onProfile?: () => void;
}

const ring = (usage: Usage | undefined) => <UsageButton usage={usage} onPress={nothing} held={null} />;
const menu = (onProfile: () => void) => <AvatarMenu self={person()} onProfile={onProfile} onSignOut={nothing} />;

interface TopBarProps extends HeadProps {
  conditions?: Condition[];
  /** The project list's drawer, at the narrow width. */
  drawer?: Drawer | null;
  /** The dot on Chat's tab. */
  dot?: boolean;
}

/** The top bar, its tabs moving the screen the router's address names, the drawer's toggle on Projects alone. */
export function WholeTopBar({ usage, onProfile = nothing, conditions = [], drawer = null, dot = false }: TopBarProps) {
  const screens = useScreens(false, true);
  return (
    <TopBarFrame
      toggle={screens.shown === 'projects' && drawer !== null && <DrawerButton drawer={drawer} tinted={false} />}
      tabs={<ScreenTabs screens={screens} dot={dot} />}
      conditions={conditions}
      onOverrule={() => Promise.reject(new Error('An overrule was made'))}
      ring={ring(usage)}
      menu={menu(onProfile)}
    />
  );
}

/** A phone's home's head. */
export function WholeHomeHead({ usage, onProfile = nothing }: HeadProps) {
  return <HomeHeadFrame ring={ring(usage)} menu={menu(onProfile)} />;
}
