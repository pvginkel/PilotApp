/**
 * The frame on a phone (F98.3, F111): no top bar and no drawer. The gold bar spans the page's top,
 * over the centre, and over it the offer of the browser's notifications, a bar of its own (F146.2);
 * the centre holds the home, the project list (F98.6), or a screen opened from it. The browser's
 * own bar takes the bottom tabs' tint, by `index.html`'s theme-colors. At a first sign-in the
 * handle step stands under the home's head (F137). The loading bar lies at the page's top. Chat,
 * once drawn, lies in the centre's place under the gold bar, a view over the home (F175.6), drawn
 * beside the frame (`_shell.tsx`); while it shows, the centre is out of sight, inert and out of view
 * (`ScreenInView`), keeping its scroll.
 */

import type { ReactNode } from 'react';
import { HandleStep } from '@/components/people/handle-step';
import { LinksProvider } from '@/components/shared/linked-text';
import { GoldBar } from '@/components/shell/gold-bar';
import { HomeHead } from '@/components/shell/home-head';
import { LoadingBar } from '@/components/shell/loading-bar';
import { NotificationsOffer } from '@/components/shell/notifications-offer';
import type { Condition } from '@/hooks/use-conditions';
import { useOverrule, type MakeOverrule } from '@/hooks/use-overrule';
import { ScreenInView } from '@/hooks/use-screens';
import { isPerson, PersonProvider, type Self } from '@/hooks/use-self';

interface PhoneFrameProps {
  self: Self | undefined;
  conditions: Condition[];
  /** Chat shows, the centre out of sight under it. */
  away: boolean;
  children: ReactNode;
}

export function PhoneFrame({ self, conditions, away, children }: PhoneFrameProps) {
  const overrule = useOverrule();
  if (self === undefined) return null;
  if (!isPerson(self)) {
    return (
      <>
        <HomeHead self={self} />
        <HandleStep self={self} />
      </>
    );
  }
  return (
    <PersonProvider value={self}>
      <LinksProvider>
        <PhoneBody offer={<NotificationsOffer handle={self.handle} />} conditions={conditions} onOverrule={overrule} away={away}>
          {children}
        </PhoneBody>
      </LinksProvider>
    </PersonProvider>
  );
}

interface PhoneBodyProps extends Omit<PhoneFrameProps, 'self'> {
  /** The offer of the browser's notifications. */
  offer?: ReactNode;
  onOverrule: MakeOverrule;
}

/** The page once the app is open, its bars over the centre around its `children`. */
export function PhoneBody({ offer, conditions, onOverrule, away, children }: PhoneBodyProps) {
  return (
    <>
      {offer}
      <LoadingBar />
      <GoldBar conditions={conditions} onOverrule={onOverrule} />
      <div className="app" data-testid="shell.app">
        <ScreenInView value={!away}>
          <main className={away ? 'centre away' : 'centre'} inert={away} data-testid="shell.centre">
            {children}
          </main>
        </ScreenInView>
      </div>
    </>
  );
}
