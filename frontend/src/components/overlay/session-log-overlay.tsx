/**
 * A work item's session log in the overlay (F69), at its own address, by the item's id, which is
 * its session's (F97): off a phone its popover over the tab showing, on a phone a view, under its
 * head (session-log-sheet.tsx). Its body (session-log-body.tsx) is the session's records, streamed
 * from the first record while it is open (F40.3), and what each turn was sent, which are read here.
 * It follows the item's state as the timeline reads it, live, so that a Resume carries the log on.
 * An address that names no work item of the project reads "The session log did not load".
 */

import { useRef, type RefObject } from 'react';
import { sessionIn } from '@/components/overlay/session-in';
import { SessionLogBody } from '@/components/overlay/session-log-body';
import { SessionLogSheet } from '@/components/overlay/session-log-sheet';
import { useSseContext } from '@/contexts/sse-context';
import { useChatStream } from '@/hooks/use-chat-stream';
import { useItemWrites } from '@/hooks/use-item-writes';
import { useSessionTransport } from '@/hooks/use-session-transport';
import { useSessionTurns } from '@/hooks/use-session-turns';
import type { TimelineItem } from '@/hooks/use-timeline';
import { useGetProjectsTimelineByProjectId } from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

type Work = components['schemas']['TimelineSchema.1fdd8ae.WorkSchema'];

interface SessionLogOverlayProps {
  projectId: string;
  sessionId: string;
}

export function SessionLogOverlay({ projectId, sessionId }: SessionLogOverlayProps) {
  const timeline = useGetProjectsTimelineByProjectId({ path: { project_id: projectId } });
  const { retry } = useItemWrites(projectId);
  const { item, work, failed } = sessionIn(timeline, sessionId);
  const body = useRef<HTMLDivElement>(null);
  return (
    <SessionLogSheet sessionId={sessionId} item={item} work={work} failed={failed} body={body} onRetry={retry}>
      {item && work && <SessionLog key={sessionId} item={item} work={work} body={body} />}
    </SessionLogSheet>
  );
}

interface SessionLogProps {
  item: TimelineItem;
  work: Work;
  body: RefObject<HTMLDivElement | null>;
}

/** The log on its session's stream and its turns' read. */
function SessionLog({ item, work, body }: SessionLogProps) {
  const { isConnected } = useSseContext();
  const stream = useChatStream(useSessionTransport(), item.id);
  useUiStateInstrumentation('session-log', {
    isLoading: stream.status === 'connecting' || stream.status === 'dropped',
    getReadyMetadata: () => ({ live: isConnected, lastSeq: stream.lastSeq }),
  });
  const sentTurns = useSessionTurns(item.id, stream.records, work.state);
  return <SessionLogBody item={item} work={work} stream={stream} sentTurns={sentTurns} body={body} />;
}
