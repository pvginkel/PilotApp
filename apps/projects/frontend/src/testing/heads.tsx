/**
 * The two heads the signed-in person's usage and menu stand in, whole: the top bar off a phone (F111)
 * and the home's head on one (F98.6), their parts that read for themselves drawn on what a test gives
 * them.
 */

import { UsageButton, type Usage } from 'pilot-agents-ui';
import { DrawerButton, type Drawer } from '@/components/shell/drawer';
import { HomeHeadFrame } from '@/components/shell/home-head';
import { AvatarMenu } from '@/components/shell/profile-menu';
import { ScreenTabs } from '@/components/shell/screen-nav';
import { TopBarFrame } from '@/components/shell/top-bar';
import type { Condition } from '@/hooks/use-conditions';
import { useScreens } from '@/hooks/use-screens';
import { APP_LAYERS } from '@/lib/keys';
import { person } from '@/testing/people';

const nothing = () => undefined;

interface HeadProps {
  /** The week's usage; undefined as before it is read. */
  usage?: Usage;
  onProfile?: () => void;
}

const ring = (usage: Usage | undefined) => <UsageButton usage={usage} onPress={nothing} held={null} layer={APP_LAYERS.usage} />;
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
