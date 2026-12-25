/**
 * Options (F164.2; the mockup's `options.js`): what the chart draws, an icon in the card's bar after
 * Relative and its one panel, which stays open over a change, greyed where the chart has nothing to
 * choose, the rows and a table. The panel is a frame, its head and its cross; each chart brings the
 * parts in it (`series-options.tsx`), made of the pieces here: a switch, a heading over some of them,
 * a line in the place of some, and a circled i that explains one. The events are a part more than one
 * chart brings (`event-options.tsx`).
 */

import { useState, type ReactNode } from 'react';
import { Info, SlidersHorizontal, X } from 'lucide-react';
import { Popover } from '@/components/shared/popover';
import { whole } from '@/lib/dashboard/figures';
import { cn } from '@/lib/utils';

/** The button and its panel; `children` the parts of the chart drawn, none where it has nothing to choose, which closes the panel. */
export function Options({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const able = children !== null;
  if (open && !able) setOpen(false);
  return (
    <Popover
      label="Options"
      className="dash-options-pop"
      testId="dashboard.options.pop"
      open={open}
      onOpenChange={setOpen}
      trigger={({ toggle }) => (
        <button
          type="button"
          className={cn('btn btn-sm btn-icon dash-toggle', !able && 'off')}
          aria-label="Options"
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-disabled={!able || undefined}
          title={able ? 'Options' : 'Options: rows and a table draw nothing to choose'}
          onClick={() => {
            if (able) toggle();
          }}
          data-testid="dashboard.options"
        >
          <SlidersHorizontal className="icon" aria-hidden="true" />
        </button>
      )}
    >
      {(close) => (
        <div className="dash-valuepane dash-options" data-testid="dashboard.options.panel">
          <div className="panehead">
            <span className="t">What the chart draws</span>
            <button type="button" className="btn btn-ghost btn-sm btn-icon" title="Close" aria-label="Close" onClick={close} data-testid="dashboard.options.close">
              <X className="icon" aria-hidden="true" />
            </button>
          </div>
          {children}
        </div>
      )}
    </Popover>
  );
}

/** Some of the parts under a heading of their own. */
export function OptionGroup({ heading, children }: { heading: string; children: ReactNode }) {
  return (
    <div role="group" aria-label={heading}>
      <div className="menu-head">{heading}</div>
      {children}
    </div>
  );
}

/** A line in the place of parts there are none of, which says why. */
export function OptionNote({ children }: { children: ReactNode }) {
  return <p className="note">{children}</p>;
}

interface OptionSwitchProps {
  label: ReactNode;
  title?: string;
  on: boolean;
  /** Why the chart cannot draw it, which greys it, its setting kept; none where it can. */
  why?: string | null;
  /** How many of it are in view. */
  count?: number;
  onToggle: () => void;
  testId: string;
}

/** A part drawn or not. */
export function OptionSwitch({ label, title, on, why = null, count, onToggle, testId }: OptionSwitchProps) {
  return (
    <button
      type="button"
      className={cn('switch dash-option', why !== null && 'off')}
      role="switch"
      aria-checked={on}
      aria-disabled={why !== null || undefined}
      title={why ?? title}
      onClick={() => {
        if (why === null) onToggle();
      }}
      data-testid={testId}
    >
      <span className="l">
        {label}
        {count !== undefined && (
          <span className="n" title="In view" data-testid={`${testId}.count`}>
            {whole(count)}
          </span>
        )}
      </span>
      <span className="track">
        <span className="knob" />
      </span>
    </button>
  );
}

/** A circled i whose words, `children`, open under it on a press. */
export function OptionInfo({ label, testId, children }: { label: string; testId: string; children: ReactNode }) {
  return (
    <Popover
      label={label}
      className="dash-option-note"
      testId={`${testId}.words`}
      trigger={({ open, toggle }) => (
        <button type="button" className="info" title={label} aria-label={label} aria-expanded={open} onClick={toggle} data-testid={testId}>
          <Info className="icon" aria-hidden="true" />
        </button>
      )}
    >
      {children}
    </Popover>
  );
}
