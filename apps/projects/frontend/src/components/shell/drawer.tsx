/**
 * The project list's drawer at the narrow width (F98.2): the button that slides it in, at the start of
 * a project's head and alone in the same place on a screen with no head (D420), the amber dot on its
 * icon's corner while any project's tile has its badge tinted (F98.7). The frame has it there
 * (`desk-frame.tsx`), the one for all its screens. A wide window has no drawer, and a phone has its home
 * in its place (F98.6).
 */

import { Menu as MenuIcon } from 'lucide-react';
import { useListTinted } from '@/hooks/use-projects';

export interface Drawer {
  open: boolean;
  toggle: () => void;
}

export function DrawerToggle({ drawer }: { drawer: Drawer }) {
  return <DrawerButton drawer={drawer} tinted={useListTinted()} />;
}

/** The button, `tinted` while a tile has its badge tinted. */
export function DrawerButton({ drawer, tinted }: { drawer: Drawer; tinted: boolean }) {
  return (
    <button
      type="button"
      className="btn btn-ghost btn-icon head-drawer"
      title="Projects"
      aria-label="Projects"
      aria-expanded={drawer.open}
      onClick={drawer.toggle}
      data-testid="shell.drawer-toggle"
    >
      <MenuIcon className="icon" aria-hidden="true" />
      {tinted && <span className="list-dot" data-testid="shell.drawer-toggle.dot" />}
    </button>
  );
}
