/**
 * An open item's head (F12): its kind's icon and label, its time with the full stamp as tooltip, a
 * confirmation's auto pilot mark (F4.4), Pilot's job on the item in whichever form it stands
 * (job.tsx, F59.1), a confirmation's reason line with its tooltip (F22.1), and the
 * Urgent and "for <user>" chips (F10.1, F107); the mark of Pilot's question to a registered
 * document's writer, where the head is its one block's (F52.2); after them what a document's head
 * adds; at its end the link icon and Discuss, the pair, quoting the item (F187.1, F39.1), then the
 * icons the head shows always: a work item's Session log and Stop, a wait's request, an action's
 * copy, its prose as Pilot wrote it. Off a phone the pair shows on the item's hover or keyboard
 * focus, taking no room until then (F187.2). A document Pilot changed in a turn after the text it was first
 * shown with says so, *Edited <time>* beside Pilot's mark (F28.7). On a phone Urgent is its
 * triangle and *Edited* a pencil, their words left to a screen reader, and a running work item's kind
 * its icon alone where only that keeps its ETA badge in the row (work.tsx); the kind never wraps, and
 * the head wraps where its parts still do not fit, so that none leaves the card, the pair and the
 * copy staying at the end of its first line; the "for" chip takes a line of its own under it, led by its icon. A
 * dot goes with the part after it, so that no row of a wrapping head ends on one. On the timeline
 * the kind is the button that folds the item, for every member, the pointer its only sign (F12.3,
 * fold.ts), its icon the spinner while this browser's fold or unfold of it waits (F148); off it,
 * and in an archived project, it is the kind alone.
 */

import type { ReactNode } from 'react';
import { Pencil, TriangleAlert, UserRound } from 'lucide-react';
import { DiscussPair } from '@/components/chat/discuss-button';
import { Avatar } from '@/components/shared/avatar';
import { BusyIcon } from '@/components/shared/busy-icon';
import { CopyButton } from '@/components/shared/copy-button';
import { Time } from '@/components/shared/time';
import { AutopilotMark } from '@/components/timeline/autopilot-mark';
import { useFolds } from '@/components/timeline/fold';
import { JobOn } from '@/components/timeline/job';
import { kindOf } from '@/components/timeline/kinds';
import { WriterAsked } from '@/components/timeline/writer-asked';
import type { ItemWrites } from '@/hooks/use-item-writes';
import { proseOf, titleOf, type Block, type TimelineItem } from '@/hooks/use-timeline';

type Reason = NonNullable<Block['because']>;

/**
 * Why Pilot asks, said plainly, never in the grants table's terms (F22.1, ui-conventions): the line
 * and its tooltip, by the Confirmation Reason's code.
 */
const WHY: Partial<Record<string, { label: string; tooltip: string }>> = {
  'auto-pilot-off': {
    label: 'Auto pilot off',
    tooltip: 'Pilot asks because auto pilot is off; under auto pilot it would go ahead',
  },
  rider: {
    label: 'Auto pilot off: other commits go too',
    tooltip: "The push carries commits that are not this project's; under auto pilot it would go ahead",
  },
  irreversible: {
    label: 'Always asks: cannot be undone',
    tooltip: 'Pilot asks for an act that cannot be undone, even under auto pilot',
  },
  'product-hold': {
    label: 'Always asks: you held this back',
    tooltip: 'You held this back; Pilot asks even under auto pilot',
  },
  'self-approval': {
    label: 'Always asks: overrules a check',
    tooltip: 'Going ahead would overrule a hold or a failed check; Pilot asks even under auto pilot',
  },
  'standing-grant': {
    label: 'Always asks: a lasting permission',
    tooltip: 'The permission would outlast the project or reach past it; Pilot asks even under auto pilot',
  },
};

/** A reason a migration adds after these reads as the record names it until it has its words here. */
function whyOf(because: Reason) {
  return WHY[because.code] ?? { label: because.name, tooltip: because.description };
}

interface ItemHeadProps {
  item: TimelineItem;
  /** The ground a confirmation asks on. */
  because?: Block['because'];
  /** A confirmation's auto pilot mark stands after the time (autopilot-mark.tsx). */
  mayTake?: boolean;
  /** Pilot asked the writer about its one block, a one-ask item's or a confirmation's, whose head this is. */
  asked?: boolean;
  /** Writes the Retry of Pilot's job on it. */
  onRetry: ItemWrites['retry'];
  /** What a document's head adds after the chips. */
  children?: ReactNode;
  /** The icons it shows always, after the pair: a work item's Session log and Stop, a wait's request. */
  acts?: ReactNode;
}

export function ItemHead({ item, because = null, mayTake = false, asked = false, onRetry, children, acts = null }: ItemHeadProps) {
  const { icon: Icon, label } = kindOf(item);
  const why = because === null ? null : whyOf(because);
  const prose = item.kind === 'action' ? proseOf(item) : '';
  const folds = useFolds();
  const kind = (
    <>
      <BusyIcon busy={folds?.busy(item.id) ?? false}>
        <Icon className="icon" aria-hidden="true" />
      </BusyIcon>
      <span className="kind-label">{label}</span>
    </>
  );
  return (
    <div className="item-head" data-testid="timeline.item.head">
      {folds === null || folds.archived ? (
        <span className="kind" data-testid="timeline.item.kind">
          {kind}
        </span>
      ) : (
        <button
          type="button"
          className="kind"
          onClick={() => folds.fold(item.id)}
          aria-expanded="true"
          title="Fold, for everyone"
          data-testid="timeline.item.kind"
        >
          {kind}
        </button>
      )}
      <Dotted>
        <Time at={item.created_at} format="clock" testId="timeline.item.time" />
      </Dotted>
      {mayTake && (
        <Dotted>
          <AutopilotMark testId="timeline.item.autopilot-mark" />
        </Dotted>
      )}
      {item.job !== null && (
        <Dotted>
          <JobOn job={item.job} onRetry={onRetry} />
        </Dotted>
      )}
      {why !== null && (
        <Dotted>
          <span className="why" title={why.tooltip} data-testid="timeline.item.why">
            {why.label}
          </span>
        </Dotted>
      )}
      {item.urgent && (
        <span className="chip urgent" data-testid="timeline.item.urgent">
          <TriangleAlert className="icon" aria-hidden="true" />
          <span className="chip-label">Urgent</span>
        </span>
      )}
      {item.for_user && (
        <span className="for-line">
          <span className="chip for" data-testid="timeline.item.for">
            <UserRound className="icon" aria-hidden="true" />
            for {item.for_user.name}
          </span>
        </span>
      )}
      {asked && <WriterAsked documentId={item.id} testId="timeline.item.writer-asked" />}
      {children}
      <DiscussPair link={item.link} name={titleOf(item)} className="item-pair" testId="timeline.item" />
      {acts}
      {prose !== '' && <CopyButton content={prose} title="Copy the action’s text" noun="action’s text" className="item-copy" testId="timeline.item.copy" />}
    </div>
  );
}

/** A part of the head behind its dot, the two one group that the head's wrap never parts. */
export function Dotted({ children }: { children: ReactNode }) {
  return (
    <span className="dotted">
      <span className="sep">·</span>
      {children}
    </span>
  );
}

/**
 * *Edited <time>*, the time of Pilot's latest such turn; on a phone a pencil in the word's place,
 * the word left to a screen reader.
 */
export function Edited({ at }: { at: string }) {
  return (
    <span className="edited" data-testid="timeline.item.edited">
      <Avatar who="pilot" size="xs" />
      <Pencil className="icon edited-icon" aria-hidden="true" />
      <span className="edited-label">Edited</span> <Time at={at} format="clock" testId="timeline.item.edited.time" />
    </span>
  );
}
