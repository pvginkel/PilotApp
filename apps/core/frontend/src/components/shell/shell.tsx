/**
 * What every address has around its screen: the bar over it, off a phone the top bar with the navigation, on one the
 * navigation's tab line at the foot. The screen is an app's, in a frame of its own, or one of the page's. At a first
 * sign-in the handle step stands in the screen's place (F137), on a phone under the home's head: no app's frame is
 * made before it.
 *
 * On a phone an app says whether the navigation shows, so it is out of sight until the app has connected, or is late.
 */

import type { ReactNode } from 'react';
import { usePhone } from 'pilot-ui';
import { HandleStep } from '@/components/people/handle-step';
import { AppFrameView } from '@/components/shell/app-frame';
import { AvatarMenu } from '@/components/shell/avatar-menu';
import { HomeHead, TopBar } from '@/components/shell/bars';
import { BarEntries, PhoneEntries } from '@/components/shell/entries';
import { NoAnswer } from '@/components/shell/no-answer';
import { useFrames } from '@/hooks/use-frames';
import { isPerson, useSelf } from '@/hooks/use-self';
import { browserHistory, usePath } from '@/lib/address';
import { ENTRIES, entryAt, type Entry } from '@/lib/apps';
import { signOut } from '@/lib/auth-redirect';

const PHONE_ENTRIES = ENTRIES.filter(({ phone }) => phone);

const goTo = ({ address }: Entry) => browserHistory.push(address, {});

export function Shell({ children }: { children: ReactNode }) {
  const { data: self } = useSelf();
  const phone = usePhone();
  const current = entryAt(usePath());
  const menu = self && <AvatarMenu self={self} onSignOut={signOut} />;
  const newcomer = self !== undefined && !isPerson(self);
  const person = self !== undefined && !newcomer;
  return (
    <>
      {!phone && <TopBar entries={person && <BarEntries entries={ENTRIES} current={current} onGo={goTo} />} menu={menu} />}
      {phone && newcomer && <HomeHead menu={menu} />}
      {newcomer && <HandleStep self={self} />}
      {person && (
        <Screen tabs={phone && <PhoneEntries entries={PHONE_ENTRIES} current={current} onGo={goTo} />}>{children}</Screen>
      )}
    </>
  );
}

/** The app's frame that is shown, with the others behind it, or else the page's own screen, which `children` is, over the `tabs`. */
function Screen({ tabs, children }: { tabs: ReactNode; children: ReactNode }) {
  const { all, shown, stands, again } = useFrames();
  return (
    <>
      <main className="screen" data-testid="shell.screen">
        {all.map((frame) => (
          <AppFrameView
            key={frame.app.name}
            frame={frame}
            shown={frame === shown}
            onStanding={(standing) => stands(frame.app, standing)}
            onAgain={(standing) => again(frame.app, standing)}
          />
        ))}
        {shown === undefined && <div className="own-screen">{children}</div>}
        {shown?.standing === 'silent' && (
          <div className="own-screen">
            <NoAnswer title={shown.app.title} />
          </div>
        )}
      </main>
      {shown?.standing !== 'opening' && tabs}
    </>
  );
}
