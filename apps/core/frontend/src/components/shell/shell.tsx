/**
 * What every address has around its screen: the bar over it, off a phone the top bar with the navigation, on one the
 * navigation's tab line at the foot. The screen is an app's, in a frame of its own, or one of the page's. At a first
 * sign-in the handle step stands in the screen's place (F137), on a phone under the home's head: no app's frame is
 * made before it.
 *
 * On a phone an app says whether the navigation shows, so it is out of sight until the app has connected, or is late.
 *
 * The page's stream of events is open for as long as somebody is signed in, and over all of the page lies the tint of a
 * connection that is down or slow.
 */

import { useEffect, useSyncExternalStore, type ReactNode } from 'react';
import { usePhone } from 'pilot-ui';
import { HandleStep } from '@/components/people/handle-step';
import { AppFrameView } from '@/components/shell/app-frame';
import { AvatarMenu } from '@/components/shell/avatar-menu';
import { HomeHead, TopBar } from '@/components/shell/bars';
import { ConnectionTint } from '@/components/shell/connection-tint';
import { BarEntries, PhoneEntries } from '@/components/shell/entries';
import { NoAnswer } from '@/components/shell/no-answer';
import { useEntryPress } from '@/hooks/use-entry-press';
import { useFrames, type Frames } from '@/hooks/use-frames';
import { isPerson, useSelf } from '@/hooks/use-self';
import { usePlace } from '@/lib/address';
import { ownCallSlow } from '@/lib/api/fetch-extensions';
import { ENTRIES, entryAt, type Entry } from '@/lib/apps';
import { signOut } from '@/lib/auth-redirect';
import { pageStream } from '@/lib/event-stream';
import { lastPlaceIn } from '@/lib/last-places';

const PHONE_ENTRIES = ENTRIES.filter(({ phone }) => phone);

export function Shell({ children }: { children: ReactNode }) {
  const { data: self } = useSelf();
  const phone = usePhone();
  const current = entryAt(usePlace().href);
  const frames = useFrames();
  const press = useEntryPress(frames);
  const go = (entry: Entry) => void press(entry);
  useEffect(() => pageStream.open(), []);
  const stream = useSyncExternalStore(pageStream.state.onChange, pageStream.state.read);
  const slow = useSyncExternalStore(ownCallSlow.onChange, ownCallSlow.read);
  const menu = self && <AvatarMenu self={self} onSignOut={signOut} />;
  const newcomer = self !== undefined && !isPerson(self);
  const person = self !== undefined && !newcomer;
  return (
    <>
      {!phone && <TopBar entries={person && <BarEntries entries={ENTRIES} current={current} onGo={go} addressOf={lastPlaceIn} />} menu={menu} />}
      {phone && newcomer && <HomeHead menu={menu} />}
      {newcomer && <HandleStep self={self} />}
      {person && (
        <Screen frames={frames} tabs={phone && <PhoneEntries entries={PHONE_ENTRIES} current={current} onGo={go} />}>
          {children}
        </Screen>
      )}
      <ConnectionTint stream={stream} slow={slow || frames.shown?.slow === true} />
    </>
  );
}

interface ScreenProps {
  frames: Frames;
  /** The navigation at a phone's foot. */
  tabs: ReactNode;
  children: ReactNode;
}

/** The app's frame that is shown, with the others behind it, or else the page's own screen, which `children` is, over the `tabs`. */
function Screen({ frames: { all, shown, opened, late, slow, again }, tabs, children }: ScreenProps) {
  return (
    <>
      <main className="screen" data-testid="shell.screen">
        {all.map((frame) => (
          <AppFrameView
            key={frame.app.name}
            frame={frame}
            shown={frame === shown}
            onOpened={(askWay) => opened(frame.app, askWay)}
            onLate={() => late(frame.app)}
            onSlow={(is) => slow(frame.app, is)}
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
