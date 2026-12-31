/**
 * On a phone, the home's head (F98.6, F111): the top bar's block of colour, a project head's
 * height, Pilot's icon on its white tile and its name, white on the primary, the usage ring
 * (F196.1), and the avatar, which opens the profile menu (F126); over the handle step too, without
 * the ring (F137). And the arrow to the home (F2.8),
 * a head's first part on every other screen, or alone at the top-left, where a head's stands, on a
 * screen with no head; the amber dot on its icon's corner while any project's tile has its badge
 * tinted (F98.7).
 */

import type { ReactNode } from 'react';
import { ArrowLeft } from 'lucide-react';
import { AgentsUsageRing } from '@/components/shell/agents-usage-ring';
import { ProfileMenu } from '@/components/shell/profile-menu';
import { useListTinted } from '@/hooks/use-projects';
import { isPerson, type Self } from '@/hooks/use-self';

export function HomeHead({ self }: { self: Self }) {
  return <HomeHeadFrame ring={isPerson(self) && <AgentsUsageRing />} menu={<ProfileMenu self={self} />} />;
}

/** The head itself, around the usage ring and the avatar with its menu, which read for themselves. */
export function HomeHeadFrame({ ring, menu }: { ring?: ReactNode; menu: ReactNode }) {
  return (
    <div className="home-head" data-testid="shell.home-head">
      <div className="brand">
        <img className="logo" src="/logo.png" alt="" />
        Pilot
      </div>
      <span className="grow" />
      {ring}
      {menu}
    </div>
  );
}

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
