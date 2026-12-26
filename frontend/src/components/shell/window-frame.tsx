/**
 * The app's frame, which fills the window at every step of the UI's size (`h-window`), whatever
 * stands in it: the bar of a new version of the app over the screen. It never scrolls itself.
 */

import type { ReactNode } from 'react';

export function WindowFrame({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-window flex-col overflow-hidden" data-testid="app-shell.root">
      {children}
    </div>
  );
}
