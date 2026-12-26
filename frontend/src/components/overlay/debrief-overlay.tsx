/**
 * A done work item's debrief in the overlay (F26.9), at its own address under the session log's, and
 * its full debrief at its address under the debrief's (F26.10): what reads the item, from the
 * project's timeline, and its debrief, and hands them to what draws them (debrief-sheet.tsx). An
 * address that names no work item of the project, or one with no debrief, reads "The debrief did not
 * load".
 */

import { DebriefSheet } from '@/components/overlay/debrief-sheet';
import { useGetItemsDebriefByItemId, useGetProjectsTimelineByProjectId } from '@/lib/api/generated/hooks';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

interface DebriefOverlayProps {
  projectId: string;
  /** The work item's id, its session's. */
  sessionId: string;
  /** The full debrief, in the debrief's place. */
  full: boolean;
}

export function DebriefOverlay({ projectId, sessionId, full }: DebriefOverlayProps) {
  const timeline = useGetProjectsTimelineByProjectId({ path: { project_id: projectId } });
  const debrief = useGetItemsDebriefByItemId({ path: { item_id: sessionId } });
  useUiStateInstrumentation('overlay.debrief', { isLoading: debrief.isLoading, error: debrief.error });
  const item = timeline.data?.items.find((each) => each.id === sessionId && each.kind === 'work');
  const failed = timeline.error !== null || debrief.error !== null || (timeline.data !== undefined && item === undefined);
  return <DebriefSheet sessionId={sessionId} full={full} item={item} debrief={debrief.data} failed={failed} />;
}
