/**
 * The texts of the conversation the reader shows (F154.7, F165.4), in batches of its calls: the reading
 * with the batch that holds the call selected first, then the others, all at once. Each is a read of its
 * own, kept current as a figure is (F160.6); one that fails stands in the banner with its Retry (F160.8),
 * the calls of the others standing.
 *
 * They are drawn after the calls and their bars, at every opening, and give way to whatever the person does
 * meanwhile (`useDeferredValue`), so that a conversation of a thousand calls never holds the page. A call's
 * texts are the same object for as long as they say the same: a read again draws anew the calls that changed.
 */

import { useDeferredValue, useMemo } from 'react';
import { useQueries, useQuery, type UseQueryResult } from '@tanstack/react-query';
import { useFailureShown } from '@/hooks/use-dashboard-view';
import { batchQuery, readingQuery } from '@/lib/dashboard/queries';
import type { Reading } from '@/lib/dashboard/reader';
import type { CallTexts } from '@/lib/dashboard/reader-texts';

type TextsOf = ReadonlyMap<number, CallTexts>;

const NONE: TextsOf = new Map();
const NO_CALLS: Reading['calls'] = [];

/** The batches of `reading` but the one it holds. */
const othersOf = (reading: Reading | undefined): number[] => (reading?.batches ?? []).filter((batch) => batch !== reading!.batch);

/** Module-level, as `useQueries` reads its results again under another function. */
function combined(results: UseQueryResult<Reading>[]) {
  return {
    calls: results.map(({ data }) => data?.calls ?? NO_CALLS),
    come: results.every(({ data }) => data !== undefined),
    fetching: results.some(({ isFetching }) => isFetching),
    failed: results.find(({ isError }) => isError),
  };
}

interface ReaderTexts {
  /** The conversation's name, what started it and whether its texts are served. */
  read: UseQueryResult<Reading>;
  /** The texts drawn, by call; a call's not come yet, or not to be read, none. */
  texts: TextsOf;
  /** Every text there is to read is drawn. */
  drawn: boolean;
  fetching: boolean;
  error: Error | null;
}

export function useReaderTexts(conversation: string, call: number | null): ReaderTexts {
  const read = useQuery(readingQuery(conversation, call));
  const rest = useQueries({ queries: othersOf(read.data).map((batch) => batchQuery(conversation, batch)), combine: combined });
  useFailureShown(read);
  useFailureShown(rest.failed);
  const first = read.data?.calls ?? NO_CALLS;
  const come = useMemo((): TextsOf => new Map([first, ...rest.calls].flatMap((calls) => calls.map((each) => [each.call, each] as const))), [first, rest.calls]);
  const texts = useDeferredValue(come, NONE);
  return {
    read,
    texts,
    drawn: read.data !== undefined && rest.come && texts === come,
    fetching: read.isFetching || rest.fetching,
    error: read.error ?? rest.failed?.error ?? null,
  };
}

/** The texts of a conversation a tab out of sight reads, held and never read; none held where it reads none. */
export function useHeldTexts(conversation: string | null): void {
  const { data } = useQuery({ ...readingQuery(conversation ?? '', null), enabled: false });
  useQueries({ queries: othersOf(data).map((batch) => ({ ...batchQuery(conversation ?? '', batch), enabled: false })) });
}
