/**
 * The frame on a phone (F98.3): no side column and no drawer. The centre is all of it, and holds the
 * home, the project list (F98.6), or a screen opened from it. What stands over and under it on the home
 * is the shell's, as the screen that shows says (`use-shell-parts.ts`). At a first sign-in the handle step
 * stands in its place (F137). The loading bar lies at its top. Chat, once drawn, lies in the centre's
 * place, a view over the home (F175.6), drawn beside the frame (`_shell.tsx`); while it shows, the centre
 * is out of sight, inert and out of view (`InView`), keeping its scroll.
 */

import type { ReactNode } from 'react';
import { InView } from 'pilot-ui';
import { HandleStep } from '@/components/people/handle-step';
import { LinksProvider } from '@/components/shared/linked-text';
import { LoadingBar } from '@/components/shell/loading-bar';
import { isPerson, PersonProvider, type Self } from '@/hooks/use-self';

interface PhoneFrameProps {
  self: Self | undefined;
  /** Chat shows, the centre out of sight under it. */
  away: boolean;
  children: ReactNode;
}

export function PhoneFrame({ self, away, children }: PhoneFrameProps) {
  if (self === undefined) return null;
  if (!isPerson(self)) return <HandleStep self={self} />;
  return (
    <PersonProvider value={self}>
      <LinksProvider>
        <PhoneBody away={away}>{children}</PhoneBody>
      </LinksProvider>
    </PersonProvider>
  );
}

/** The page once the app is open, the centre around its `children`. */
export function PhoneBody({ away, children }: Omit<PhoneFrameProps, 'self'>) {
  return (
    <div className="app" data-testid="shell.app">
      <LoadingBar />
      <InView value={!away}>
        <main className={away ? 'centre away' : 'centre'} inert={away} data-testid="shell.centre">
          {children}
        </main>
      </InView>
    </div>
  );
}
