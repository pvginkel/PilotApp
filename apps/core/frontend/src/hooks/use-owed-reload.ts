/**
 * A reload that is owed, of the whole page or of an app's alone, held for as long as it would take something from
 * somebody (reload-hold.ts).
 */

import { useEffect, useRef } from 'react';
import type { Hold } from '@/lib/reload-hold';
import { emitTestEvent } from '@/lib/test/event-emitter';

/** How often a held reload looks again whether it is free. */
const LOOK_MS = 1000;

interface OwedReload {
  /** What is loaded again, for the test event. */
  of: string;
  isOwed: boolean;
  /** What holds it back at this moment; `returning` as the tab comes back into view. */
  hold: (returning: boolean) => Hold | null;
  reload: () => void;
}

/**
 * While `isOwed`, looks for a moment at which the reload is free: at once, every second after, and as the tab comes back
 * into view. While it waits, a test event says why.
 */
export function useOwedReload({ of, isOwed, hold, reload }: OwedReload): void {
  const now = useRef({ hold, reload });
  useEffect(() => {
    now.current = { hold, reload };
  });
  useEffect(() => {
    if (!isOwed) return undefined;
    let held: Hold | null = null;
    let isReloading = false;
    const look = (returning: boolean) => {
      if (isReloading) return;
      const hold = now.current.hold(returning);
      if (hold === null) {
        isReloading = true;
        now.current.reload();
      } else if (hold !== held) {
        held = hold;
        emitTestEvent({ kind: 'ui_state', scope: 'shell.reload', phase: 'loading', metadata: { of, held } });
      }
    };
    const onVisible = () => {
      if (document.visibilityState === 'visible') look(true);
    };
    const timer = setInterval(() => look(false), LOOK_MS);
    document.addEventListener('visibilitychange', onVisible);
    look(false);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [of, isOwed]);
}
