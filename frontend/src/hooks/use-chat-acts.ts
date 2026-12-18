/**
 * The writes of a chat of Chat's: a new chat's first Send, which makes it on the pick, the model and
 * the effort (F179.3), its answer into the page as the chat read; then a person's message to it,
 * whoever started it, which resumes it where it is stopped (F180.3); the Stop of its party's answer,
 * by anyone in it, whoever sent the message (F182.11), its answer into the chat as read; a pick on
 * a chat whose environment is gone, which binds it to an environment of its repository for
 * everyone (F180.5), its answer into the chat and its row as read; and the mark that the person saw
 * it to its end (use-seen.ts), its answer into the chat and its row as read, which the server tells
 * the person's other devices at once (`read`). A refusal is the query client's toast, the API's
 * words. Their form events are `chats.start`'s, `chats.send`'s, `chats.stop`'s, `chats.bind`'s and
 * `chats.read`'s.
 *
 * The composer's words and the messages standing from their Send are kept by the chat (F182.12,
 * design 7 decision 6), under `chats/<chat id>` (`chatComposerKey`), and a new chat's under
 * `chats/new` until its first Send makes it.
 */

import { useQueryClient } from '@tanstack/react-query';
import { patchListedChat } from '@/hooks/use-chat-list';
import { knowOpenChat, patchOpenChat, type OpenChat } from '@/hooks/use-open-chat';
import { shownAtEnd, useSeen, useShownAtEnd } from '@/hooks/use-seen';
import {
  usePostStandaloneChats,
  usePostStandaloneChatsMessagesByChatId,
  usePostStandaloneChatsStopByChatId,
  usePutStandaloneChatsEnvironmentByChatId,
  usePutStandaloneChatsReadByChatId,
} from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

type FirstSend = components['schemas']['StandaloneChatSendRequestSchema.10cbd67'];

/** The key a chat's composer keeps its words and its stand-ins by. */
export const chatComposerKey = (chatId: string): string => `chats/${chatId}`;

/** The key a new chat's composer keeps them by until its first Send makes the chat. */
export const NEW_CHAT = 'chats/new';

/** The chats whose composer takes the focus as it is drawn: one a new chat's first Send made, the focus coming from its field. */
const FOCUS_ASKED = new Set<string>();

/** The chat's composer takes the focus as it is drawn. */
export const askFocus = (chatId: string): void => void FOCUS_ASKED.add(chatId);

/** Whether the chat's composer was asked to take the focus as it is drawn; asked once. */
export const focusAsked = (chatId: string): boolean => FOCUS_ASKED.delete(chatId);

/** The signed-in person's first Send to a new chat, which makes it; answers the chat made, or null where the server refused it and so made nothing. */
export function useStartChat() {
  const queryClient = useQueryClient();
  const mutation = usePostStandaloneChats();
  const act = (body: FirstSend): Promise<OpenChat | null> => {
    trackFormSubmit('chats.start');
    return mutation.mutateAsync({ body }).then(
      (chat) => {
        trackFormSuccess('chats.start', { chat: chat.id });
        knowOpenChat(queryClient, chat);
        return chat;
      },
      () => {
        trackFormError('chats.start');
        return null;
      },
    );
  };
  return { act };
}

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

/** The signed-in person's pick on the chat whose environment is gone: the chat bound to the environment `environmentId`, its composer taking the focus once it is. */
export function useBindChat(chatId: string) {
  const queryClient = useQueryClient();
  const mutation = usePutStandaloneChatsEnvironmentByChatId();
  const fields = { chat: chatId };
  const act = (environmentId: string): Promise<void> => {
    trackFormSubmit('chats.bind', fields);
    return mutation.mutateAsync({ path: { chat_id: chatId }, body: { environment_id: environmentId } }).then(
      (chat) => {
        trackFormSuccess('chats.bind', fields);
        askFocus(chatId);
        patchOpenChat(queryClient, chatId, chat);
        patchListedChat(queryClient, chatId, chat);
      },
      () => trackFormError('chats.bind', fields),
    );
  };
  return { act };
}

/** The chats this page shows at their end now, which Chat's tab's dot reads too (use-chat-tab-dot.ts). */
export const CHATS_AT_END = shownAtEnd();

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
