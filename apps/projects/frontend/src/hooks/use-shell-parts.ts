/**
 * What the app's page has of the shell's parts on a phone: Pilot's bar over the home, with its name and the
 * avatar (F98.6), and the navigation at the foot of the home and of Chat's list, a page of the home
 * (F175.5). A project, an open chat and every view over them have neither. The shell shows a part where the
 * app says so (pilot-core-frame), and off a phone it goes by none of this.
 */

import { useLayoutEffect } from 'react';
import { frame } from '@/lib/frame';

interface Parts {
  homeBar: boolean;
  navigation: boolean;
}

/** What each screen that shows has of them, the last one's what holds: one comes and another goes in either order. */
const shown = new Set<Parts>();

const tell = () => frame().want([...shown].at(-1) ?? { homeBar: false, navigation: false });

/** Has the shell show the navigation, and with `homeBar` Pilot's bar, for as long as the screen that is drawn `shows`. */
export function useShellParts(shows: boolean, { homeBar = false } = {}): void {
  useLayoutEffect(() => {
    if (!shows) return undefined;
    const parts = { homeBar, navigation: true };
    shown.add(parts);
    tell();
    return () => {
      shown.delete(parts);
      tell();
    };
  }, [shows, homeBar]);
}
