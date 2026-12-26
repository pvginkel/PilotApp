/**
 * The writes of a project's timeline, which its container holds and its feed takes: those on its
 * items (use-item-writes.ts), an item's fold and unfold (F12.3), the ready box's Resume of a new
 * project (F48.3), and the Stop of Pilot's answer in a conversation (use-conversations.ts). A fold
 * and the Resume answer once every screen has read them back: until then a second press would ask
 * for what the record refuses. Their form events are `timeline.fold`'s, `timeline.unfold`'s and
 * `timeline.ready.resume`'s.
 */

import { useMemo } from 'react';
import { useConversationStop } from '@/hooks/use-conversations';
import { told, useItemWrites, written, type ItemWrites } from '@/hooks/use-item-writes';
import { usePostItemsFoldByItemId, usePostItemsUnfoldByItemId, usePostProjectsTransitionsByProjectId } from '@/lib/api/generated/hooks';
import { UNTIL_READ } from '@/lib/api/until-read';

export interface TimelineWrites extends ItemWrites {
  fold: (itemId: string) => Promise<void>;
  unfold: (itemId: string) => Promise<void>;
  resumeProject: () => Promise<void>;
  stopConversation: (conversationId: string) => Promise<void>;
}

export function useTimelineWrites(projectId: string): TimelineWrites {
  const items = useItemWrites(projectId);
  const { mutateAsync: fold } = usePostItemsFoldByItemId(UNTIL_READ);
  const { mutateAsync: unfold } = usePostItemsUnfoldByItemId(UNTIL_READ);
  const { mutateAsync: transition } = usePostProjectsTransitionsByProjectId(UNTIL_READ);
  const stopConversation = useConversationStop(projectId);
  return useMemo(
    () => ({
      ...items,
      fold: (itemId) => written('timeline.fold', { item: itemId }, () => fold({ path: { item_id: itemId } })),
      unfold: (itemId) => written('timeline.unfold', { item: itemId }, () => unfold({ path: { item_id: itemId } })),
      resumeProject: () =>
        written('timeline.ready.resume', { project: projectId }, () =>
          transition({ path: { project_id: projectId }, body: { kind: 'resumed' } }),
        ).then(told),
      stopConversation,
    }),
    [items, projectId, fold, unfold, transition, stopConversation],
  );
}
