/** The page's frame, which fills the window and never scrolls itself. What stands in it has the UI's size (shell.css), an app's frame aside. */

import type { ReactNode } from 'react';

export function WindowFrame({ children }: { children: ReactNode }) {
  return (
    <div className="window" data-testid="app-shell.root">
      {children}
    </div>
  );
}
