/**
 * The frame on a phone (F98.3): no side column and no drawer. The centre is all of it, and holds the
 * home, the project list (F98.6), or a screen opened from it. What stands over and under it on the home
 * is the shell's, as the screen that shows says (`use-shell-parts.ts`). The loading bar lies at its top.
 * Chat, once drawn, lies in the centre's place, a view over the home (F175.6), drawn beside the frame
 * (`_shell.tsx`); while it shows, the centre is out of sight, inert and out of view (`InView`), keeping
 * its scroll. In a frame that the shell hides it is out of view too.
 */

import type { ReactNode } from 'react';
import { InView } from 'pilot-ui';
import { LinksProvider } from '@/components/shared/linked-text';
import { LoadingBar } from '@/components/shell/loading-bar';

interface PhoneFrameProps {
  /** Chat shows, the centre out of sight under it. */
  away: boolean;
  /** It is what shows, in a frame that the shell shows. */
  inView: boolean;
  children: ReactNode;
}

export function PhoneFrame({ away, inView, children }: PhoneFrameProps) {
  return (
    <LinksProvider>
      <PhoneBody away={away} inView={inView}>{children}</PhoneBody>
    </LinksProvider>
  );
}

/** The centre around its `children`, with no links read for what is in it. */
export function PhoneBody({ away, inView, children }: PhoneFrameProps) {
  return (
    <div className="app" data-testid="shell.app">
      <LoadingBar />
      <InView value={inView}>
        <main className={away ? 'centre away' : 'centre'} inert={away} data-testid="shell.centre">
          {children}
        </main>
      </InView>
    </div>
  );
}
