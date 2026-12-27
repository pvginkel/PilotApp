/**
 * The events a chart draws, a part of its Options (F164.2, F164.6; the mockup's `options.js`,
 * `eventsSection`), the same for each chart that has events: a switch per kind the chart holds, its
 * sign, its name and how many are in view, the errors first and the rest after them, each group under
 * its heading, one with none saying so.
 */

import type { EventKind } from '@/lib/dashboard/events';
import { EventSign } from './event-sign';
import { OptionGroup, OptionNote, OptionSwitch } from './options';

interface EventOptionsProps {
  kinds: readonly EventKind[];
  /** What the kinds were looked for in, "this scope". */
  where: string;
  onToggle: (kind: EventKind) => void;
}

export function EventOptions({ kinds, where, onToggle }: EventOptionsProps) {
  const groups = [
    { heading: 'Error events', held: kinds.filter((kind) => kind.isError) },
    { heading: 'Other events', held: kinds.filter((kind) => !kind.isError) },
  ];
  return groups.map(({ heading, held }) => (
    <OptionGroup key={heading} heading={heading}>
      {held.length === 0 && <OptionNote>None in {where}</OptionNote>}
      {held.map((kind) => (
        <OptionSwitch
          key={kind.key}
          label={
            <>
              <EventSign kind={kind.key} isError={kind.isError} />
              <span className="t" title={kind.label}>
                {kind.label}
              </span>
            </>
          }
          on={kind.drawn}
          count={kind.count}
          onToggle={() => onToggle(kind)}
          testId={`dashboard.options.event.${kind.key}`}
        />
      ))}
    </OptionGroup>
  ));
}
