/**
 * The one write on a conversation with Pilot about the project (F44, F150.24): the Stop of Pilot's
 * answer in it, by any person, its box's on the timeline (conversation.tsx) and its transcript's
 * (conversation-overlay.tsx). Its answer says at once that Pilot no longer answers there, into the
 * timeline as read; then every screen reads again. A refusal is the query client's toast, the API's
 * words. Its form events are `conversation.stop`'s.
 */

import { useQueryClient } from '@tanstack/react-query';
import { usePostProjectsConversationsStopByProjectIdAndConversationId } from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { patchQueryData } from '@/lib/patch-query';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

type Timeline = components['schemas']['TimelineSchema.1fdd8ae'];

const timelineOf = (projectId: string) => ['getProjectsTimelineByProjectId', { path: { project_id: projectId } }];

/** The signed-in person's Stop of Pilot's answer in a conversation of the project (F44). */
export function useStopConversation(projectId: string, conversationId: string) {
  const queryClient = useQueryClient();
  const mutation = usePostProjectsConversationsStopByProjectIdAndConversationId();
  const fields = { project: projectId, conversation: conversationId };
  const act = (): Promise<void> => {
    trackFormSubmit('conversation.stop', fields);
    return mutation.mutateAsync({ path: { project_id: projectId, conversation_id: conversationId } }).then(
      (stopped) => {
        trackFormSuccess('conversation.stop', fields);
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
      },
      () => trackFormError('conversation.stop', fields),
    );
  };
  return { act, pending: mutation.isPending };
}
