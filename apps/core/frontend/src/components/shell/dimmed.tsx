/**
 * The page's own parts under a modal dialog of the app's that shows: as dark as the app's page is under it, so that the
 * two look like one page (pilot-ui's dialog.css has the layer that both lie under). A press on it is one beside the
 * dialog, which the app hears of, and reaches nothing else. The layer stays for the whole of the press, so that no part
 * under it gets the rest, and a toast stands over it, as over a dialog of the page's own.
 */

import { useEffect } from 'react';

export function Dimmed({ onPress }: { onPress: () => void }) {
  // A press would take the focus out of the app's frame, where the dialog has it, one on a toast too.
  useEffect(() => {
    const keepFocus = (event: MouseEvent) => event.preventDefault();
    document.addEventListener('mousedown', keepFocus, true);
    return () => document.removeEventListener('mousedown', keepFocus, true);
  }, []);
  return <div className="overlay dimmed" onClick={onPress} data-testid="shell.dimmed" />;
}
