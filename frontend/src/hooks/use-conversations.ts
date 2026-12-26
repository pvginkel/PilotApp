/**
 * The one write on a conversation with Pilot about the project (F44, F150.24): the Stop of Pilot's
 * answer in it, by any person, its box's on the timeline (conversation.tsx) and its transcript's
 * (conversation-overlay.tsx). Its answer says at once that Pilot no longer answers there, into the
 * timeline as read; then every screen reads again. A refusal is the query client's toast, the API's
 * words. Its form events are `conversation.stop`'s.
 */

import { useCallback, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { told, written } from '@/hooks/use-item-writes';
import { usePostProjectsConversationsStopByProjectIdAndConversationId } from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { patchQueryData } from '@/lib/patch-query';

type Timeline = components['schemas']['TimelineSchema.1fdd8ae'];

const timelineOf = (projectId: string) => ['getProjectsTimelineByProjectId', { path: { project_id: projectId } }];

/** The write of the signed-in person's Stop of Pilot's answer in a conversation of the project, by the conversation's id (F44). */
export function useConversationStop(projectId: string): (conversationId: string) => Promise<void> {
  const queryClient = useQueryClient();
  const { mutateAsync } = usePostProjectsConversationsStopByProjectIdAndConversationId();
  return useCallback(
    (conversationId) =>
      written('conversation.stop', { project: projectId, conversation: conversationId }, () =>
        mutateAsync({ path: { project_id: projectId, conversation_id: conversationId } }),
      ).then((stopped) => {
        patchQueryData<Timeline>(queryClient, timelineOf(projectId), (timeline) =>
          timeline === undefined
            ? undefined
            : {
                ...timeline,
                conversations: timeline.conversations.map((each) =>
                  each.id === stopped.id
                    ? {
                        ...each,
                        answering: stopped.answering,
                        answering_since: stopped.answering ? each.answering_since : null,
                        closed_at: stopped.closed_at,
                        close_cause: stopped.close_cause,
                      }
                    : each,
                ),
              },
        );
        return told();
      }),
    [queryClient, projectId, mutateAsync],
  );
}

/** The Stop as its button takes it: it waits from the press until Pilot no longer answers there, or the write is refused. */
export function useStopConversation(stop: () => Promise<void>) {
  const [pending, setPending] = useState(false);
  const settled = () => setPending(false);
  const act = () => {
    setPending(true);
    void stop().then(settled, settled);
  };
  return { act, pending };
}
