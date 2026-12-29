/**
 * The repositories Create offers (F177.10), from GET /api/projects/ui/environments/repositories, as
 * KubeCoder's `RepoSearch` (its `vscode-desktop/lib/create.ts`), here `searcher()`, reads them: with
 * nothing typed KubeCoder's recent ones, read at once; with text, its search for the text, trimmed, a
 * quarter of a second after the last key, a blank text the recent ones again. The last answer stands
 * while a read runs, and one that later typing overtook is dropped. A press on a repository ends the
 * search, as KubeCoder hides its picker on accept: a read under way, or a key's still to send, answers
 * nothing, until a key is typed again. A request that fails is a toast, the
 * last answer standing. Each read emits its list-loading test events under `envs.create.repositories`,
 * its text their `query`: `loading` as it is sent, then `ready` with its `repositories`, `aborted`
 * where later typing overtook it, or `error`.
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useToast } from '@/hooks/use-toast';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import { emitTestEvent } from '@/lib/test/event-emitter';
import { TestEventKind, type ListLoadingTestEvent } from '@/lib/test/test-events';
import { parseApiError } from '@/lib/utils/error-parsing';

/** The wait after the last key before the search is read, KubeCoder's. */
const SEARCH_DEBOUNCE_MS = 250;

const SCOPE = 'envs.create.repositories';

const emit = (phase: ListLoadingTestEvent['phase'], metadata: Record<string, unknown>) =>
  emitTestEvent({ kind: TestEventKind.LIST_LOADING, scope: SCOPE, phase, metadata });

/** An answer: the text it answers, trimmed, and its repositories, or the read's failure in the controller's words. */
export interface RepoListing {
  query: string;
  repositories: string[] | null;
  reason: string | null;
  detail: string | null;
}

/** Reads the repositories for a text, trimmed, the recent ones for an empty one; refused where the request fails. */
type RepoRead = (query: string) => Promise<Omit<RepoListing, 'query'>>;

interface RepoSearch {
  /** The last answer; null until the first lands. */
  listing: RepoListing | null;
  /** A key typed: the text as it stands now. */
  query: (text: string) => void;
  /** A repository pressed: the reads under way and to come answer nothing, until a key is typed again. */
  end: () => void;
}

export function useRepoSearch(): RepoSearch {
  const { showException } = useToast();
  const [listing, setListing] = useState<RepoListing | null>(null);
  const failed = useRef(showException);
  useLayoutEffect(() => {
    failed.current = showException;
  });
  const search = useRef<Searcher | null>(null);
  useEffect(() => {
    const own = searcher(readRepositories, setListing, (error) => {
      failed.current(parseApiError(error), error);
    });
    search.current = own;
    own.start();
    return () => {
      own.dispose();
      search.current = null;
    };
  }, []);
  return { listing, query: (text) => search.current?.query(text), end: () => search.current?.end() };
}

async function readRepositories(query: string): ReturnType<RepoRead> {
  const result = await api.GET('/api/projects/ui/environments/repositories', { params: { query: query === '' ? {} : { q: query } } });
  if (result.error) throw toApiError(result.error, result.response.status);
  return result.data;
}

type Searcher = ReturnType<typeof searcher>;

/** The reads behind the list, each under the generation it was asked in: a later one supersedes it. */
export function searcher(ask: RepoRead, answer: (listing: RepoListing) => void, fail: (error: unknown) => void) {
  let generation = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const run = (text: string, delay: number) => {
    const at = ++generation;
    clearTimeout(timer);
    const query = text.trim();
    const read = async () => {
      emit('loading', { query });
      const found = await ask(query);
      if (at !== generation) {
        emit('aborted', { query });
        return;
      }
      answer({ query, ...found });
      emit('ready', { query, repositories: found.repositories });
    };
    const go = () => {
      read().catch((error: unknown) => {
        emit('error', { query });
        if (at === generation) fail(error);
      });
    };
    if (delay === 0) go();
    else timer = setTimeout(go, delay);
  };

  const end = () => {
    generation += 1;
    clearTimeout(timer);
  };

  return {
    start: () => run('', 0),
    query: (text: string) => run(text, SEARCH_DEBOUNCE_MS),
    end,
    dispose: end,
  };
}
