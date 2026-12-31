/**
 * What every address has around its screen: the bar over it, off a phone the top bar. At a first sign-in the
 * handle step stands in the screen's place (F137), on a phone under the home's head: no screen opens before it.
 */

import type { ReactNode } from 'react';
import { usePhone } from 'pilot-ui';
import { HandleStep } from '@/components/people/handle-step';
import { AvatarMenu } from '@/components/shell/avatar-menu';
import { HomeHead, TopBar } from '@/components/shell/bars';
import { isPerson, useSelf } from '@/hooks/use-self';
import { signOut } from '@/lib/auth-redirect';

export function Shell({ children }: { children: ReactNode }) {
  const { data: self } = useSelf();
  const phone = usePhone();
  const menu = self && <AvatarMenu self={self} onSignOut={signOut} />;
  const newcomer = self !== undefined && !isPerson(self);
  return (
    <>
      {!phone && <TopBar menu={menu} />}
      {phone && newcomer && <HomeHead menu={menu} />}
      {newcomer && <HandleStep self={self} />}
      {self !== undefined && !newcomer && children}
    </>
  );
}
