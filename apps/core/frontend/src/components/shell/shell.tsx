/**
 * What every address has around its screen: the offer of this browser's notifications over all of it, until it is
 * answered; the bar, off a phone the top bar with the navigation, the gold bar's badges and the usage ring, on one the
 * gold bar's lines and the head of the home with the ring, where the app asks for that; and on a phone the
 * navigation's tab line at the foot, unless the app has none there. The screen is an app's, in a frame of its own, or one
 * of the page's. At a first sign-in the handle step stands in the screen's place (F137), on a phone under the home's
 * head: no app's frame is made before it, and nothing that Core has of the apps shows. It starts anew as the window
 * crosses a phone's width. The profile page, which the avatar's menu opens, lies over a phone's home and its navigation.
 *
 * What an app asks of the page holds while its frame shows, and for no other screen: its title too, and that the page's
 * own parts are as dark as the app's page under a modal dialog. On a phone neither the head nor the navigation is there
 * before the app has said what it wants, but the navigation is where an app doesn't answer.
 *
 * While nothing of the page's own is open the focus is in the app's frame that shows (use-focus-place.ts), and a press
 * there reaches nothing while something is (clear-layer.tsx). `?` opens the list of keys over the frame and all, from the
 * frame too (keys.ts).
 *
 * The dots of the navigation and the gold bar are what Core has of every app, on every screen (use-standing.ts).
 *
 * The page's stream of events is open for as long as somebody is signed in, and over all of the page lies the tint of a
 * connection that is down or slow. Each time it is back the page looks for a newer version of itself, and loads itself
 * again for one, as for an app that it doesn't fit (page-reload.ts), once that takes nothing from the person.
 */

import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { usePhone } from 'pilot-ui';
import { HandleStep } from '@/components/people/handle-step';
import { AppFrameView } from '@/components/shell/app-frame';
import { AvatarMenu } from '@/components/shell/avatar-menu';
import { HomeHead, TopBar } from '@/components/shell/bars';
import { ClearLayer } from '@/components/shell/clear-layer';
import { ConnectionTint } from '@/components/shell/connection-tint';
import { Dimmed } from '@/components/shell/dimmed';
import { BarEntries, PhoneEntries } from '@/components/shell/entries';
import { GoldBadges, GoldBar } from '@/components/shell/gold-bar';
import { KeysList } from '@/components/shell/keys-list';
import { NoAnswer } from '@/components/shell/no-answer';
import { useSignOut } from '@/exceptions/device-notifications';
import { NotificationsOffer } from '@/exceptions/notifications-offer';
import { AgentsUsageRing } from '@/exceptions/usage-ring';
import { useAgentsUsageTold } from '@/exceptions/use-usage-told';
import { useAppToasts } from '@/hooks/use-app-toasts';
import { useConditionPress } from '@/hooks/use-condition-press';
import { useEntryPress } from '@/hooks/use-entry-press';
import { useFocusPlace } from '@/hooks/use-focus-place';
import { useFrames, type Frames } from '@/hooks/use-frames';
import { useNewerVersion } from '@/hooks/use-newer-version';
import { OVER_HOME } from '@/hooks/use-over-home';
import { useOwedReload } from '@/hooks/use-owed-reload';
import { usePageTitle } from '@/hooks/use-page-title';
import { isPerson, useSelf, type Self } from '@/hooks/use-self';
import { useStanding } from '@/hooks/use-standing';
import { browserHistory, usePlace } from '@/lib/address';
import { ownCallSlow } from '@/lib/api/fetch-extensions';
import { allPages } from '@/lib/app-frames';
import { ENTRIES, entryAt, type Entry } from '@/lib/apps';
import { pageStream } from '@/lib/event-stream';
import { keyboardUp } from '@/lib/keyboard';
import { useKeysListKey } from '@/lib/keys';
import { lastPlaceIn } from '@/lib/last-places';
import { pageReload } from '@/lib/page-reload';
import { isAnySaving } from '@/lib/presses';
import { isProfile, PROFILE } from '@/lib/profile-address';
import { reloadHold } from '@/lib/reload-hold';

const PHONE_ENTRIES = ENTRIES.filter(({ phone }) => phone);

export function Shell({ children }: { children: ReactNode }) {
  const { data: self } = useSelf();
  const phone = usePhone();
  const { href } = usePlace();
  const current = entryAt(href);
  const frames = useFrames();
  const press = useEntryPress(frames);
  const go = (entry: Entry) => void press(entry);
  useEffect(() => pageStream.open(), []);
  const stream = useSyncExternalStore(pageStream.state.onChange, pageStream.state.read);
  const slow = useSyncExternalStore(ownCallSlow.onChange, ownCallSlow.read);
  const keyboard = useSyncExternalStore(keyboardUp.onChange, keyboardUp.read);
  const queryClient = useQueryClient();
  useNewerVersion();
  useOwedReload({
    of: 'page',
    isOwed: useSyncExternalStore(pageReload.isOwed.onChange, pageReload.isOwed.read),
    hold: (returning) => reloadHold(allPages(), isAnySaving() || queryClient.isMutating() > 0, returning),
    reload: pageReload.reload,
  });
  const { dots, conditions } = useStanding(self?.handle ?? null);
  const gold = { conditions, onPress: useConditionPress() };
  const openProfile = () => {
    if (!isProfile(href)) browserHistory.push(PROFILE, phone ? OVER_HOME : {});
  };
  const signOut = useSignOut();
  const menu = self && <AvatarMenu self={self} onProfile={openProfile} onSignOut={signOut} />;
  const newcomer = self !== undefined && !isPerson(self);
  const person = self !== undefined && !newcomer;
  const ring = person && <AgentsUsageRing />;
  const { shown } = frames;
  const { title, navigation = true, homeBar = false, dialog = false } = shown?.wants ?? {};
  usePageTitle(title);
  const [keysList, setKeysList] = useState(false);
  useKeysListKey(() => setKeysList(!keysList));
  const tabs = shown === undefined ? !isProfile(href) : shown.standing === 'silent' || (shown.standing === 'open' && navigation);
  return (
    <>
      <OwnPart under={dialog}>
        {self && isPerson(self) && <NotificationsOffer handle={self.handle} />}
        {!phone && (
          <TopBar
            entries={person && <BarEntries entries={ENTRIES} current={current} dots={dots} onGo={go} addressOf={lastPlaceIn} />}
            badges={<GoldBadges {...gold} />}
            ring={ring}
            menu={menu}
          />
        )}
        {phone && person && <GoldBar {...gold} />}
        {phone && (newcomer || homeBar) && <HomeHead ring={ring} menu={menu} />}
      </OwnPart>
      {newcomer && <HandleStep key={phone ? 'on a phone' : 'off a phone'} self={self} />}
      {person && (
        <Screen frames={frames} self={self}>
          {children}
        </Screen>
      )}
      <OwnPart under={dialog}>{person && phone && tabs && <PhoneEntries entries={PHONE_ENTRIES} current={current} dots={dots} onGo={go} keyboardUp={keyboard} />}</OwnPart>
      {dialog && <Dimmed onPress={shown!.page!.pressBeside} />}
      {keysList && <KeysList onClose={() => setKeysList(false)} />}
      <ConnectionTint stream={stream} slow={slow || shown?.slow === true} />
    </>
  );
}

/** A part of the page's own, which nothing gives the focus while it is `under` a modal dialog of the app's. */
function OwnPart({ under, children }: { under: boolean; children: ReactNode }) {
  return (
    <div className="own-part" inert={under}>
      {children}
    </div>
  );
}

interface ScreenProps {
  frames: Frames;
  self: Self;
  children: ReactNode;
}

/** The app's frame that is shown, with the others behind it, or else the page's own screen, which `children` is. */
function Screen({ frames, self, children }: ScreenProps) {
  const { all, shown } = frames;
  const toasts = useAppToasts();
  useAgentsUsageTold();
  const screen = useRef<HTMLElement>(null);
  const seen = shown?.standing === 'open';
  useFocusPlace(screen, seen ? `${shown.app.name}, ${shown.attempt}` : 'the page’s own');
  return (
    <main ref={screen} className="screen" tabIndex={-1} data-testid="shell.screen">
      {all.map((frame) => (
        <AppFrameView key={frame.app.name} frame={frame} shown={frame === shown} person={self} frames={frames} toasts={toasts} />
      ))}
      {shown === undefined && <div className="own-screen">{children}</div>}
      {shown?.standing === 'silent' && (
        <div className="own-screen">
          <NoAnswer title={shown.app.title} />
        </div>
      )}
      {seen && <ClearLayer />}
    </main>
  );
}
