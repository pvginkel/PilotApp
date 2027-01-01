/**
 * On a phone, the arrow to the home (F2.8), a head's first part on every screen of a project's; the amber dot on
 * its icon's corner while any project's tile has its badge tinted (F98.7).
 */

import { ArrowLeft } from 'lucide-react';
import { useListTinted } from '@/hooks/use-projects';

export function HomeButton({ onHome }: { onHome: () => void }) {
  return <HomeArrow tinted={useListTinted()} onHome={onHome} />;
}

/** The arrow to the home, `tinted` while a tile has its badge tinted. */
export function HomeArrow({ tinted, onHome }: { tinted: boolean; onHome: () => void }) {
  return (
    <button
      type="button"
      className="btn btn-ghost btn-icon head-home"
      title="All projects"
      aria-label="All projects"
      onClick={onHome}
      data-testid="shell.home-button"
    >
      <ArrowLeft className="icon" aria-hidden="true" />
      {tinted && <span className="list-dot" data-testid="shell.home-button.dot" />}
    </button>
  );
}
