/**
 * The overlay around a work item's session log (F69, session-log-overlay.tsx): its head is "Session
 * log", the session's id its tooltip, over the item's title and its environment in a work item's env
 * chip (environment-chip.tsx), going nowhere, once its start has one, none for Pilot's own work
 * (F26.3); a worker's run's carries Pilot's job after its turn, in whichever form it stands, whose
 * log then takes its place, on a phone pushed over it (F59.1); on a phone the Debrief, where the item
 * has one, opening the debrief over it (F26.6), and the link icon and Discuss, quoting the item
 * (F69.1, D127, F187.1).
 */

import type { ReactNode, RefObject } from 'react';
import { ScrollText } from 'lucide-react';
import { DiscussPair } from '@/components/chat/discuss-button';
import { DidNotLoad, Overlay } from '@/components/overlay/overlay';
import { EnvironmentChip } from '@/components/shared/environment-chip';
import { LinkedText } from '@/components/shared/linked-text';
import { DebriefButton } from '@/components/timeline/debrief-button';
import { JobOn } from '@/components/timeline/job';
import type { ItemWrites } from '@/hooks/use-item-writes';
import { useOverlayClose } from '@/hooks/use-overlay-close';
import { usePhone } from '@/hooks/use-phone';
import { titleOf, type TimelineItem } from '@/hooks/use-timeline';

type Work = NonNullable<TimelineItem['work']>;

interface SessionLogSheetProps {
  sessionId: string;
  /** The session's item and its work, once read. */
  item: TimelineItem | undefined;
  work: Work | undefined;
  /** The read failed, or its address names no work item of the project. */
  failed: boolean;
  /** Writes the Retry of the job after its turn. */
  onRetry: ItemWrites['retry'];
  /** Its body, which scrolls. */
  body: RefObject<HTMLDivElement | null>;
  /** The log, once its item is read. */
  children: ReactNode;
}

export function SessionLogSheet({ sessionId, item, work, failed, onRetry, body, children }: SessionLogSheetProps) {
  const close = useOverlayClose();
  const phone = usePhone();
  return (
    <Overlay
      showing={`session ${sessionId}`}
      titles={item && work && <Titles item={item} work={work} />}
      acts={
        item && (
          <>
            {item.after_turn !== null && <JobOn job={item.after_turn} testId="overlay.job" onRetry={onRetry} />}
            {phone && work?.debriefed && <DebriefButton itemId={item.id} testId="overlay.debrief" />}
            {phone && work && <DiscussPair link={item.link} name={titleOf(item)} title="Discuss: ask Pilot about this session" testId="overlay" />}
          </>
        )
      }
      foot={null}
      onClose={close}
      bodyRef={body}
      ownScroll
    >
      {failed ? <DidNotLoad what="The session log" /> : children}
    </Overlay>
  );
}

function Titles({ item, work }: { item: TimelineItem; work: Work }) {
  return (
    <>
      <h2 title={`Session ${item.id}`} data-testid="overlay.title">
        <ScrollText className="icon" aria-hidden="true" /> Session log
      </h2>
      <div className="sub" data-testid="overlay.sub">
        <span data-testid="session-log.item">
          <LinkedText text={titleOf(item)} />
        </span>
        {/* The dot goes with the chip, so that no line ends on it. */}
        {!work.pilots_own && work.environment !== null && (
          <span className="log-env">
            <span>·</span>
            <EnvironmentChip name={work.environment.name} testId="session-log.environment" />
          </span>
        )}
      </div>
    </>
  );
}
