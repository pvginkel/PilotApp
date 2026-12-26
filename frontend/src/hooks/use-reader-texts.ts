/**
 * The texts of the conversation the reader shows (F154.7, F165.4), in batches of its calls: the reading
 * with the batch that holds the call selected first, then the others, all at once, their long blocks cut.
 * Where the full texts add up to little enough they follow in one answer; past that a cut block is asked
 * whole as a person opens it (`ask`), and either is put in the cut one's place (`reader-whole.ts`). Each is a
 * read of its own, kept current as a figure is (F160.6); one that fails stands in the banner with its Retry
 * (F160.8), the texts of the others standing.
 *
 * They are drawn after the calls and their bars, at every opening, and give way to whatever the person does
 * meanwhile (`useDeferredValue`), so that a conversation of a thousand calls never holds the page. A call's
 * texts are the same object for as long as they say the same: a read again draws anew the calls that changed.
 */

import { useCallback, useDeferredValue, useMemo, useState } from 'react';
import { useQueries, useQuery, type UseQueryResult } from '@tanstack/react-query';
import { useFailureShown } from '@/hooks/use-dashboard-view';
import { batchQuery, blockQuery, readingQuery, textsQuery } from '@/lib/dashboard/queries';
import type { Reading } from '@/lib/dashboard/reader';
import type { CallTexts, Place } from '@/lib/dashboard/reader-texts';
import { byCall, cutAt, isCut, whole, type PlacedBlock } from '@/lib/dashboard/reader-whole';

type TextsOf = ReadonlyMap<number, CallTexts>;

const NONE: TextsOf = new Map();
const NO_CALLS: Reading['calls'] = [];
const NO_BLOCKS: PlacedBlock[] = [];

/** The batches of `reading` but the one it holds. */
const othersOf = (reading: Reading | undefined): number[] => (reading?.batches ?? []).filter((batch) => batch !== reading!.batch);

/** What several reads come to: what `held` has of each, whether all have come, and the failure of the first refused. */
function together<Answer, Held>(results: UseQueryResult<Answer>[], held: (data: Answer | undefined) => Held) {
  return {
    held: results.map(({ data }) => held(data)),
    come: results.every(({ data }) => data !== undefined),
    fetching: results.some(({ isFetching }) => isFetching),
    failed: results.find(({ isError }) => isError),
  };
}

/** Module-level both, as `useQueries` reads its results again under another function. */
const batchesOf = (results: UseQueryResult<Reading>[]) => together(results, (data) => data?.calls ?? NO_CALLS);
const blocksOf = (results: UseQueryResult<{ block: PlacedBlock | null }>[]) => together(results, (data) => data?.block ?? null);

const samePlace = (one: Place, other: Place) => one.call === other.call && one.part === other.part && one.index === other.index;

interface ReaderTexts {
  /** The conversation's name, what started it, whether its texts are served and how they come. */
  read: UseQueryResult<Reading>;
  /** The texts drawn, by call; a call's not come yet, or not to be read, none. */
  texts: TextsOf;
  /** Every text there is to read is drawn, whole but for those that come as they open. */
  drawn: boolean;
  /** Asks the block at a place whole, where it does not come by itself; the same function always. */
  ask: (place: Place) => void;
  fetching: boolean;
  error: Error | null;
}

export function useReaderTexts(conversation: string, call: number | null): ReaderTexts {
  const read = useQuery(readingQuery(conversation, call));
  const rest = useQueries({ queries: othersOf(read.data).map((batch) => batchQuery(conversation, batch)), combine: batchesOf });
  const first = read.data?.calls ?? NO_CALLS;
  const calls = useMemo(() => [first, ...rest.held].flat(), [first, rest.held]);

  const follow = useMemo(() => read.data?.whole === true && rest.come && calls.some(isCut), [read.data?.whole, rest.come, calls]);
  const full = useQuery({ ...textsQuery(conversation), enabled: follow });
  const [asked, setAsked] = useState<readonly Place[]>([]);
  const ask = useCallback((place: Place) => setAsked((was) => (was.some((each) => samePlace(each, place)) ? was : [...was, place])), []);
  // One asked that the conversation, gone on since, holds elsewhere or whole is asked no more.
  const wanted = read.data?.whole === false ? asked.filter((place) => cutAt(calls, place)) : [];
  const blocks = useQueries({ queries: wanted.map((place) => blockQuery(conversation, place)), combine: blocksOf });

  const failed = [read, rest.failed, follow ? full : undefined, blocks.failed].find((query) => query?.isError);
  useFailureShown(read);
  useFailureShown(rest.failed);
  useFailureShown(follow ? full : undefined);
  useFailureShown(blocks.failed);

  const placed = useMemo(() => byCall([...(full.data?.texts ?? NO_BLOCKS), ...blocks.held.filter((block) => block !== null)]), [full.data?.texts, blocks.held]);
  const come = useMemo((): TextsOf => new Map(calls.map((each) => [each.call, whole(each, placed.get(each.call))])), [calls, placed]);
  const texts = useDeferredValue(come, NONE);
  return {
    read,
    texts,
    drawn: read.data !== undefined && rest.come && (!follow || full.data !== undefined) && blocks.come && texts === come,
    ask,
    fetching: read.isFetching || rest.fetching || full.isFetching || blocks.fetching,
    error: failed?.error ?? null,
  };
}

/** The texts of a conversation a tab out of sight reads, held and never read; none held where it reads none. */
export function useHeldTexts(conversation: string | null): void {
  const { data } = useQuery({ ...readingQuery(conversation ?? '', null), enabled: false });
  useQueries({ queries: othersOf(data).map((batch) => ({ ...batchQuery(conversation ?? '', batch), enabled: false })) });
  useQuery({ ...textsQuery(conversation ?? ''), enabled: false });
}
