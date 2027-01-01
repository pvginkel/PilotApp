/**
 * The page's bar in its two forms, each the one block of colour, white on the primary, with Pilot's mark and name
 * and at its right the usage ring and the avatar (F111, F196.1): the top bar off a phone, the navigation and the gold
 * bar's badges after the name, and the head of a phone's home (F98.6). And what stands on a phone where a head would,
 * over a screen of the page's own, which has none.
 */

import type { ReactNode } from 'react';
import { ArrowLeft } from 'lucide-react';

interface BarProps {
  /** The usage ring, for a person with a handle. */
  ring?: ReactNode;
  /** The avatar and its menu, once the person is read. */
  menu: ReactNode;
}

const Brand = () => (
  <div className="brand">
    <img className="logo" src="/logo.png" alt="" />
    Pilot
  </div>
);

interface TopBarProps extends BarProps {
  /** The navigation, for a person with a handle. */
  entries?: ReactNode;
  /** The gold bar's badges. */
  badges?: ReactNode;
}

export function TopBar({ entries, badges, ring, menu }: TopBarProps) {
  return (
    <header className="topbar" data-testid="app-shell.topbar">
      <Brand />
      {entries}
      {badges}
      <div className="spacer" />
      {ring}
      {menu}
    </header>
  );
}

export function HomeHead({ ring, menu }: BarProps) {
  return (
    <div className="home-head" data-testid="shell.home-head">
      <Brand />
      <div className="spacer" />
      {ring}
      {menu}
    </div>
  );
}

export function BackBar({ onBack }: { onBack: () => void }) {
  return (
    <div className="back-bar">
      <button type="button" className="btn btn-ghost btn-icon" title="Back" aria-label="Back" onClick={onBack} data-testid="shell.back">
        <ArrowLeft className="icon" aria-hidden="true" />
      </button>
    </div>
  );
}
