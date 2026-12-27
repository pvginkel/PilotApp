/**
 * Chat's list of chats (F178.1), everyone's, as GET /api/standalone-chats reads them: by their last
 * message, newest first, twenty to a page, more pages read on demand; with find text, the server's
 * matches over every chat, paged the same way, a change of the text starting again at one page. The
 * pages shown are read again, together, as a chat moves (`standalone_chat_changed`), as an
 * environment is renamed or goes (`fleet_changed`), as the stream comes up, so that nothing missed
 * while it was down stays missed, and when the window regains the focus. The rows of the text
 * before stand until a new text's first read lands. `failed` while its latest read failed, whatever
 * an earlier one read. Its list events are `chats.list`'s.
 */

import { useEffect } from 'react';
import { keepPreviousData, useInfiniteQuery, useQueryClient, type InfiniteData, type QueryClient } from '@tanstack/react-query';
import { useSseContext } from '@/contexts/sse-context';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import type { components } from '@/lib/api/generated/types';
import { patchQueryData } from '@/lib/patch-query';
import { useListLoadingInstrumentation } from '@/lib/test/query-instrumentation';

type ChatPage = components['schemas']['StandaloneChatListSchema.10cbd67'];
export type ListedChat = ChatPage['chats'][number];

const LIST = 'standaloneChatList';
const PAGE = 20;
/** The server's events that move what a row shows. */
const MOVED = ['standalone_chat_changed', 'fleet_changed'];

/** Writes `patch` over the chat's row in every page read, a write's answer, leaving each as stale as it was. */
export function patchListedChat(queryClient: QueryClient, chatId: string, patch: Partial<ListedChat>): void {
  for (const [queryKey] of queryClient.getQueriesData({ queryKey: [LIST] })) {
    patchQueryData<InfiniteData<ChatPage>>(queryClient, queryKey, (data) =>
      data === undefined
        ? undefined
        : { ...data, pages: data.pages.map((page) => ({ ...page, chats: page.chats.map((chat) => (chat.id === chatId ? { ...chat, ...patch } : chat)) })) },
    );
  }
}

export interface ChatList {
  /** The chats the pages read hold, in the list's order; undefined until the first read lands. */
  chats: ListedChat[] | undefined;
  /** How many chats the list holds after them. */
  more: number;
  /** The find text, trimmed, that the chats were read for. */
  found: string;
  failed: boolean;
  /** Shows the next page. */
  showMore: () => void;
}

export function useChatList(find: string): ChatList {
  const queryClient = useQueryClient();
  const { isConnected, addEventListener } = useSseContext();
  const text = find.trim();
  const query = useInfiniteQuery({
    queryKey: [LIST, text],
    queryFn: async ({ pageParam, signal }) => {
      const { data, error, response } = await api.GET('/api/standalone-chats', {
        params: { query: { find: text === '' ? undefined : text, offset: pageParam, limit: PAGE } },
        signal,
      });
      if (error !== undefined) throw toApiError(error, response.status);
      return { ...data, find: text };
    },
    initialPageParam: 0,
    getNextPageParam: (last, pages) => (last.more > 0 ? pages.reduce((count, page) => count + page.chats.length, 0) : undefined),
    placeholderData: keepPreviousData,
    refetchOnWindowFocus: 'always',
  });

  // A text left is read afresh, from its first page, when it is typed again.
  useEffect(() => () => queryClient.removeQueries({ queryKey: [LIST, text], exact: true }), [queryClient, text]);

  useEffect(() => {
    const unsubscribes = MOVED.map((event) => addEventListener(event, () => void queryClient.invalidateQueries({ queryKey: [LIST] })));
    return () => unsubscribes.forEach((unsubscribe) => unsubscribe());
  }, [addEventListener, queryClient]);

  useEffect(() => {
    if (isConnected) void queryClient.invalidateQueries({ queryKey: [LIST] }, { cancelRefetch: false });
  }, [isConnected, queryClient]);

  const pages = query.data?.pages;
  const chats = pages === undefined ? undefined : once(pages.flatMap((page) => page.chats));
  const more = pages?.at(-1)?.more ?? 0;

  useListLoadingInstrumentation({
    scope: 'chats.list',
    isLoading: query.isLoading,
    isFetching: query.isFetching,
    error: query.error,
    getReadyMetadata: () => ({ find: text, count: chats?.length ?? 0, more }),
  });

  return {
    chats,
    more,
    found: pages?.[0]?.find ?? text,
    failed: query.error !== null,
    showMore: () => void query.fetchNextPage(),
  };
}

/** A chat that moved between two pages' reads stands once, where it was read first. */
function once(chats: ListedChat[]): ListedChat[] {
  const seen = new Set<string>();
  return chats.filter((chat) => {
    if (seen.has(chat.id)) return false;
    seen.add(chat.id);
    return true;
  });
}
