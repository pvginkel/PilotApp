/**
 * The writes of a chat of Chat's that exists (F178.5, F178.6): a person's message to it, whoever
 * started it, which resumes it where it is stopped (F180.3); the Stop of its party's answer, by
 * anyone in it, whoever sent the message (F182.11), its answer into the chat as read; and the mark
 * that the person saw it to its end (use-seen.ts), its answer into the chat and its row as read,
 * which the server tells the person's other devices at once (`read`). A refusal is the query
 * client's toast, the API's words. Their form events are `chats.send`'s, `chats.stop`'s and
 * `chats.read`'s.
 *
 * The composer's words and the messages standing from their Send are kept by the chat (F182.12,
 * design 7 decision 6), under `chats/<chat id>` (`chatComposerKey`).
 */

import { useQueryClient } from '@tanstack/react-query';
import { patchListedChat } from '@/hooks/use-chat-list';
import { patchOpenChat } from '@/hooks/use-open-chat';
import { shownAtEnd, useSeen, useShownAtEnd } from '@/hooks/use-seen';
import {
  usePostStandaloneChatsMessagesByChatId,
  usePostStandaloneChatsStopByChatId,
  usePutStandaloneChatsReadByChatId,
} from '@/lib/api/generated/hooks';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

/** The key a chat's composer keeps its words and its stand-ins by. */
export const chatComposerKey = (chatId: string): string => `chats/${chatId}`;

/** The signed-in person's message to the chat, the words verbatim; answers whether the server took it. */
export function useChatSend(chatId: string) {
  const mutation = usePostStandaloneChatsMessagesByChatId();
  const fields = { chat: chatId };
  const act = (words: string): Promise<boolean> => {
    trackFormSubmit('chats.send', fields);
    return mutation.mutateAsync({ path: { chat_id: chatId }, body: { words } }).then(
      () => {
        trackFormSuccess('chats.send', fields);
        return true;
      },
      () => {
        trackFormError('chats.send', fields);
        return false;
      },
    );
  };
  return { act };
}

/** The signed-in person's Stop of the party's answer in the chat. */
export function useChatStop(chatId: string) {
  const queryClient = useQueryClient();
  const mutation = usePostStandaloneChatsStopByChatId();
  const fields = { chat: chatId };
  const act = (): Promise<void> => {
    trackFormSubmit('chats.stop', fields);
    return mutation.mutateAsync({ path: { chat_id: chatId } }).then(
      (chat) => {
        trackFormSuccess('chats.stop', fields);
        patchOpenChat(queryClient, chatId, chat);
      },
      () => trackFormError('chats.stop', fields),
    );
  };
  return { act, pending: mutation.isPending };
}

/** The chats this page shows at their end now. */
const CHATS_AT_END = shownAtEnd();

/** Whether the unread dot stands on the chat's row: the server says it unread, and this page does not show it at its end. */
export function useChatRowDot(chatId: string, unread: boolean): boolean {
  const shown = useShownAtEnd(CHATS_AT_END, chatId);
  return unread && !shown;
}

/** The chat, which this page shows at its end while `atEnd`, seen there whenever the server says a reply in it is unread. */
export function useChatSeen(chatId: string, atEnd: boolean, unread: boolean): void {
  const queryClient = useQueryClient();
  const { mutateAsync, isPending } = usePutStandaloneChatsReadByChatId();
  useSeen(chatId, atEnd, unread, {
    shown: CHATS_AT_END,
    form: 'chats.read',
    fields: { chat: chatId },
    mark: () =>
      mutateAsync({ path: { chat_id: chatId } }).then(({ unread: still }) => {
        patchOpenChat(queryClient, chatId, { unread: still });
        patchListedChat(queryClient, chatId, { unread: still });
      }),
    pending: isPending,
  });
}
