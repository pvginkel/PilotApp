/**
 * The dot on Chat's tab (F175.4): whether any chat holds a reply the signed-in person has not seen,
 * as GET /api/standalone-chats/unread says over every chat, by the rule a row's `unread` follows; so
 * the same on every device of the person's and each person's own. It is read from the page's load,
 * whether Chat has shown or not, and read again as a chat moves (`standalone_chat_changed`: a turn's
 * end and a chat made, which every person hears, and the person's own read mark, which their own
 * connections hear), as the stream comes up, so that what changed while it was down is caught up,
 * and when the window regains the focus; meanwhile it stands as last read. A reply that ends in a
 * chat this page shows at its end, and what else moves that chat meanwhile, its title among it, is
 * read for only once the chat's mark lands, or once the chat no longer shows so: a reply watched as
 * it lands puts no dot on the tab (use-chat-acts.ts). No project's event moves it, and it moves no
 * project's dot (F43). Its reads are `shell.chat-dot`'s ui_state events.
 */

import { useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useSseContext } from '@/contexts/sse-context';
import { CHATS_AT_END } from '@/hooks/use-chat-acts';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

const KEY = ['standaloneChatsUnread'];

interface ChatChanged {
  chat_id: string;
  change: string;
}

export function useChatTabDot(): boolean {
  const queryClient = useQueryClient();
  const { isConnected, addEventListener } = useSseContext();
  const query = useQuery({
    queryKey: KEY,
    queryFn: async ({ signal }) => {
      const { data, error, response } = await api.GET('/api/standalone-chats/unread', { signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data.unread;
    },
    refetchOnWindowFocus: 'always',
  });
  const unread = query.data === true;
  useUiStateInstrumentation('shell.chat-dot', { isLoading: query.isFetching, error: query.error, getReadyMetadata: () => ({ unread }) });

  useEffect(() => {
    const again = () => void queryClient.invalidateQueries({ queryKey: KEY });
    // The chats whose reply ended while this page showed them at their end, their mark to come.
    const held = new Set<string>();
    const unsubscribes = [
      addEventListener('standalone_chat_changed', (data) => {
        const { chat_id: chatId, change } = data as ChatChanged;
        if (change === 'read') held.delete(chatId);
        else if (held.has(chatId) || (change === 'turn_ended' && CHATS_AT_END.has(chatId))) {
          held.add(chatId);
          return;
        }
        again();
      }),
      CHATS_AT_END.subscribe(() => {
        for (const chatId of held) {
          if (CHATS_AT_END.has(chatId)) continue;
          held.delete(chatId);
          again();
        }
      }),
    ];
    return () => unsubscribes.forEach((unsubscribe) => unsubscribe());
  }, [addEventListener, queryClient]);

  useEffect(() => {
    if (isConnected) void queryClient.invalidateQueries({ queryKey: KEY }, { cancelRefetch: false });
  }, [isConnected, queryClient]);

  return unread;
}
