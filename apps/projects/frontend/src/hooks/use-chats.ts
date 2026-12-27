/**
 * A project's chats as the Chat tab reads them (F40.3): the definition chat first where one exists,
 * then the project's chats in the order they opened, each open or closed, and whether Pilot is
 * answering in it, with the model and effort a message to the chat runs on (F44.2), a new project's
 * first message's the brain's as deployed; read again when the window regains the focus and on
 * `project_changed` (use-project-events.ts). `pending` while the read has nothing yet, `failed` while its latest
 * attempt failed, whatever an earlier one read (F113).
 *
 * The composer's writes (F38, F44): a person's message, a new project's first among them, which
 * makes its draft (F46.1), and the Stop of Pilot's answer, by any person whoever sent the message. Each answer says at once whether Pilot answers in its chat, into
 * the list as read; then every screen reads again. A refusal is the query client's toast, the API's
 * words. Their form events are `chat.send`'s, `projects.new`'s and `chat.stop`'s.
 *
 * The unread dot (F43): the list says whether a reply of Pilot's came after the person last saw the
 * chat to its end, on any device, and the dot stands on the Chat tab, the panel's or the phone's,
 * while it does and this page does not show the chat at its end. Shown there, in a page in view, the chat is
 * marked seen (use-seen.ts), its answer into the list as read: a reply watched arriving leaves no dot. No other browser hears of
 * the mark; each drops its dot at its next read of the list. Its form events are `chat.read`'s.
 */

import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { wallClock } from '@/hooks/use-now';
import { changedUnshown } from '@/hooks/use-project-events';
import type { ProjectHead } from '@/hooks/use-projects';
import { shownAtEnd, useShownAtEnd, type useSeen } from '@/hooks/use-seen';
import {
  useGetProjectsChatModel,
  useGetProjectsChatsByProjectId,
  usePostProjects,
  usePostProjectsChatMessagesByProjectId,
  usePostProjectsChatStopByProjectId,
  usePutProjectsChatReadByProjectId,
} from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import type { RunsOn } from '@/lib/chat/runs-on';
import { patchQueryData } from '@/lib/patch-query';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

type ChatList = components['schemas']['ChatListSchema.f9d9b43'];
export type Chat = ChatList['chats'][number];
type TurnState = components['schemas']['ChatTurnSchema.f9d9b43']['state'];

/** The chats as read, or where their read stands without one to show (F113). */
export type ChatRead = ChatList | 'pending' | 'failed';

/** The states of a chat's session a message leaves it in while Pilot answers: the Stop's. */
const ANSWERING: readonly TurnState[] = ['held', 'starting', 'running'];

const chatsOf = (projectId: string) => ['getProjectsChatsByProjectId', { path: { project_id: projectId } }];

/** Whether the project changed while no screen showed its chats, and their list has not been read since: as held, it may lack a chat. */
export const chatsChangedUnshown = (projectId: string): boolean => changedUnshown(chatsOf(projectId));

/** The project's chats as read, and whether a read of them is under way. */
export function useProjectChats(projectId: string): { read: ChatRead; reading: boolean } {
  const query = useGetProjectsChatsByProjectId({ path: { project_id: projectId } }, { refetchOnWindowFocus: 'always' });
  useUiStateInstrumentation('panel.chat', { isLoading: query.isLoading, error: query.error });
  return { read: query.error !== null ? 'failed' : (query.data ?? 'pending'), reading: query.isFetching };
}

/** Whether Pilot answers in the chat, into the project's list as read; a chat it does not hold yet comes with its next read. */
function setAnswering(queryClient: QueryClient, projectId: string, chatId: string, answering: boolean): void {
  patchQueryData<ChatList>(queryClient, chatsOf(projectId), (list) =>
    list === undefined ? undefined : { ...list, chats: list.chats.map((chat) => (chat.id === chatId ? { ...chat, answering } : chat)) },
  );
}

/** When this page's person pressed Send, by the wall clock, for each message the server took from this page: by its chat's session and its Turn. */
const pressedAt = new Map<string, number>();

/** When this page's person pressed Send for the session's Turn; none for a message this page did not send. */
export const sentFromHere = (sessionId: string, turn: number): number | undefined => pressedAt.get(`${sessionId}:${turn}`);

/**
 * The signed-in person's message to the project's chat, the words verbatim, its press of Send kept
 * by this page's clock; answers whether the server took it.
 */
export function useSendMessage(projectId: string) {
  const queryClient = useQueryClient();
  const mutation = usePostProjectsChatMessagesByProjectId();
  const fields = { project: projectId };
  const act = (words: string): Promise<boolean> => {
    const pressed = wallClock();
    trackFormSubmit('chat.send', fields);
    return mutation.mutateAsync({ path: { project_id: projectId }, body: { words } }).then(
      (turn) => {
        pressedAt.set(`${turn.chat}:${turn.seq}`, pressed);
        trackFormSuccess('chat.send', fields);
        setAnswering(queryClient, projectId, turn.chat, ANSWERING.includes(turn.state));
        return true;
      },
      () => {
        trackFormError('chat.send', fields);
        return false;
      },
    );
  };
  return { act };
}

/**
 * The signed-in person's first message to a new project, which makes its draft, its definition chat
 * started with the words (F46.1), the draft's head into the page as read; answers the head, or null
 * where the server refused it and so made nothing.
 */
export function useStartProject() {
  const queryClient = useQueryClient();
  const mutation = usePostProjects();
  const act = (words: string): Promise<ProjectHead | null> => {
    trackFormSubmit('projects.new');
    return mutation.mutateAsync({ body: { words } }).then(
      (draft) => {
        trackFormSuccess('projects.new', { project: draft.id });
        queryClient.setQueryData(['getProjectsByProjectId', { path: { project_id: draft.id } }], draft);
        return draft;
      },
      () => {
        trackFormError('projects.new');
        return null;
      },
    );
  };
  return { act, pending: mutation.isPending };
}

/** What a new project's first message runs on, the brain's model and effort as deployed; undefined until read. */
export const useNewProjectRunsOn = (): RunsOn | undefined => useGetProjectsChatModel().data;

/** The signed-in person's Stop of Pilot's answer in the project's open chat (F44). */
export function useStopChat(projectId: string) {
  const queryClient = useQueryClient();
  const mutation = usePostProjectsChatStopByProjectId();
  const fields = { project: projectId };
  const act = (): Promise<void> => {
    trackFormSubmit('chat.stop', fields);
    return mutation.mutateAsync({ path: { project_id: projectId } }).then(
      (chat) => {
        trackFormSuccess('chat.stop', fields);
        setAnswering(queryClient, projectId, chat.id, chat.answering);
      },
      () => trackFormError('chat.stop', fields),
    );
  };
  return { act, pending: mutation.isPending };
}

/** The projects whose chat this page shows at its end now. */
const PROJECTS_AT_END = shownAtEnd();

/** The mark of a project's chat as seen, as `useSeen` makes it. */
export type SeenMark = Parameters<typeof useSeen>[3];

/** Whether the unread dot stands on the project's Chat tab. */
export function useChatDot(projectId: string): boolean {
  const { data } = useGetProjectsChatsByProjectId({ path: { project_id: projectId } }, { refetchOnWindowFocus: 'always' });
  const shown = useShownAtEnd(PROJECTS_AT_END, projectId);
  return data?.unread === true && !shown;
}

/**
 * The mark of the project's chat as seen, its place into the list as read, which the chat makes
 * where it shows at its end and the list says a reply is unread (use-seen.ts).
 */
export function useSeenMark(projectId: string): SeenMark {
  const queryClient = useQueryClient();
  const { mutateAsync, isPending } = usePutProjectsChatReadByProjectId();
  return {
    shown: PROJECTS_AT_END,
    form: 'chat.read',
    fields: { project: projectId },
    mark: () =>
      mutateAsync({ path: { project_id: projectId } }).then((place) =>
        patchQueryData<ChatList>(queryClient, chatsOf(projectId), (list) => (list === undefined ? undefined : { ...list, ...place })),
      ),
    pending: isPending,
  };
}
