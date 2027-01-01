/**
 * The chat open in Chat's conversation (F178.3, F178.4), as GET /api/projects/ui/chat/<id> reads
 * it: its title, where it runs, whether its party answers and its people. Read again as it moves
 * (`standalone_chat_changed` naming it, the person's read mark in it among them), as an environment is
 * renamed or goes (`fleet_changed`), as these begin to be heard and each time the stream is back
 * (`channels.ts`), and when the window regains the focus. `failed` while its latest read failed, `notHeld` where it failed for Pilot
 * holding no such chat.
 */

import { useEffect } from 'react';
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { usePerson } from '@/hooks/use-person';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import type { components } from '@/lib/api/generated/types';
import { CHATS, ENVIRONMENTS, marksOf } from '@/lib/channel-names';
import { follow } from '@/lib/channels';
import type { ChatChanged } from '@/lib/chat/transcript';
import { patchQueryData } from '@/lib/patch-query';
import { readAgain } from '@/lib/read-again';
import { is404Error } from '@/lib/utils/error-parsing';

export type OpenChat = components['schemas']['StandaloneChatSchema.10cbd67'];
/** A chat in an environment's environment, as the chat names it (F182.7). */
export type ChatEnvironment = NonNullable<OpenChat['environment']>;

/** The chat's environment where KubeCoder no longer has it (F180.5); null for one it has, stopped or not, and for a Pilot chat. */
export function goneEnvironment(chat: OpenChat): ChatEnvironment | null {
  return chat.environment !== null && chat.environment.gone ? chat.environment : null;
}

const KEY = 'standaloneChat';

/** Writes `patch` over the chat as read, a write's answer, where it is read. */
export function patchOpenChat(queryClient: QueryClient, chatId: string, patch: Partial<OpenChat>): void {
  patchQueryData<OpenChat>(queryClient, [KEY, chatId], (chat) => (chat === undefined ? undefined : { ...chat, ...patch }));
}

/** The chat as a write answered it, read now: the chat a new chat's first Send made. */
export function knowOpenChat(queryClient: QueryClient, chat: OpenChat): void {
  queryClient.setQueryData([KEY, chat.id], chat);
}

export function useOpenChat(chatId: string): { chat: OpenChat | undefined; failed: boolean; notHeld: boolean } {
  const queryClient = useQueryClient();
  const { handle } = usePerson();
  const query = useQuery({
    queryKey: [KEY, chatId],
    queryFn: async ({ signal }) => {
      const { data, error, response } = await api.GET('/api/projects/ui/chat/{chat_id}', { params: { path: { chat_id: chatId } }, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data;
    },
    refetchOnWindowFocus: 'always',
  });

  useEffect(() => {
    const again = () => void queryClient.invalidateQueries({ queryKey: [KEY, chatId] });
    return follow([CHATS, marksOf(handle), ENVIRONMENTS], {
      hears: {
        standalone_chat_changed: (data) => {
          if ((data as ChatChanged).chat_id === chatId) again();
        },
        fleet_changed: again,
      },
      live: () => readAgain({ queryKey: [KEY, chatId] }),
    });
  }, [queryClient, chatId, handle]);

  return { chat: query.data, failed: query.error !== null, notHeld: is404Error(query.error) };
}
