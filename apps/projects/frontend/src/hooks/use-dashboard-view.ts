/**
 * One view of the dashboard as it is read (F160.6, F160.8): the state an address carries, read
 * through the server's normal form (`addressQuery`), then its answer, keyed by the parts of the state
 * it is read of (`answerQuery`): in order or over time its series, else its By's rows, which a table
 * draws as a table and lanes as rows until their own slice draws them. While a new state's answer is
 * on its way the last answer stays drawn, as it was drawn, and where a read fails it stays drawn too,
 * the failure beside it with its Retry.
 */

import { createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { keepPreviousData, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { addressQuery, answerQuery, stateOf, type Answer, type Shape } from '@/lib/dashboard/queries';
import type { Rows } from '@/lib/dashboard/rows-layout';
import type { Series } from '@/lib/dashboard/series-layout';
import { answerKey, isSeries, placeKey, readState, type ViewState } from '@/lib/dashboard/state';
import { sameZoom, type Zoom } from '@/lib/dashboard/window';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

/** What failed: what it said, when, and a read's Retry; a write has none. */
export interface Failure {
  error: Error;
  at: number;
  retry?: () => void;
}

/** A read's failure, with its Retry; none where it has not failed. */
export function failureOf(query: UseQueryResult<unknown>): Failure | null {
  return query.isError ? { error: query.error, at: query.errorUpdatedAt, retry: () => void query.refetch() } : null;
}

/** Takes how a reader's read stands: its failure, none where it stands well. */
type Stand = (reader: string, failure: Failure | null) => void;

/** Where the reads of the tab at hand apart from its rows say how they stand. */
export const ReadFailures = createContext<Stand | null>(null);

/** What `ReadFailures` hands down, `stand`, and the failures of the reads that stand failed, each until its reader has another, none, or leaves. */
export function useReadFailures(): { reads: readonly Failure[]; stand: Stand } {
  const [failed, setFailed] = useState<ReadonlyMap<string, Failure>>(new Map());
  const stand = useCallback<Stand>(
    (reader, failure) =>
      setFailed((was) => {
        if (failure === null ? !was.has(reader) : was.get(reader) === failure) return was;
        const next = new Map(was);
        if (failure === null) next.delete(reader);
        else next.set(reader, failure);
        return next;
      }),
    [],
  );
  return { reads: [...failed.values()], stand };
}

/** A read apart from the view's rows, `query`, in the banner while it stands failed, with its Retry; none, nothing shown. */
export function useFailureShown(query: UseQueryResult<unknown> | undefined): void {
  useFailureStands(query === undefined ? null : failureOf(query));
}

/** `failure`, a read's, in the banner until the read stands well or its reader leaves; the same one for as long as its error is. */
export function useFailureStands(failure: Failure | null): void {
  const stand = useContext(ReadFailures)!;
  const reader = useId();
  const latest = useRef(failure);
  useLayoutEffect(() => {
    latest.current = failure;
  });
  const error = failure?.error ?? null;
  useEffect(() => stand(reader, latest.current), [stand, reader, error]);
  useEffect(() => () => stand(reader, null), [stand, reader]);
}

export interface DashboardView {
  /** The state in its normal form, the last the server wrote back; none before the first. */
  state: ViewState | null;
  /** The answer drawn: the state's, else the last one drawn; none before the first. */
  answer: Answer | undefined;
  /** Whether rows are drawn as a table. */
  table: boolean;
  /** Whether Relative reads the figures drawn (`rel=1`), a look-only part. */
  relative: boolean;
  /** The answer drawn is of the place the state is in: its time, its By, its presentation and its scope. */
  inPlace: boolean;
  /** The window the answer is drawn in, the state's; while the next place's is on its way, the one it was drawn in last. */
  zoom: Zoom;
  /** An answer for another state is on its way. */
  changing: boolean;
  failure: Failure | null;
}

/** The shape of the answer `state` draws. */
export const shapeOf = (state: ViewState): Shape => (isSeries(state) ? 'series' : 'rows');

/** The view `written` names, a state as an address carries it; none for no state. */
export function useDashboardView(written: string | null): DashboardView {
  const queryClient = useQueryClient();
  const address = useQuery({ ...addressQuery(queryClient, written ?? ''), enabled: written !== null });
  useUiStateInstrumentation('dashboard.address', { isLoading: address.isFetching, error: address.error });
  // The last state the server wrote back: a text it refuses leaves the view at the one before.
  const [normal, setNormal] = useState<string | null>(null);
  const read = address.data === undefined ? null : stateOf(address.data.address);
  if (read !== null && read !== normal) setNormal(read);
  // One object for as long as the state stands: a render moves nothing that is drawn from its parts.
  const state = useMemo(() => (normal === null ? null : readState(normal)), [normal]);
  const key = state === null ? null : answerKey(state);

  const shape = state === null ? 'rows' : shapeOf(state);
  const answer = useQuery({ ...answerQuery(shape, key ?? ''), enabled: key !== null, placeholderData: keepPreviousData });
  useUiStateInstrumentation(`dashboard.${shape}`, {
    isLoading: answer.isFetching,
    error: answer.error,
    getReadyMetadata: () => ({ key }),
    getErrorMetadata: () => ({ key }),
  });
  const [drawn, setDrawn] = useState<Answer | undefined>(undefined);
  if (answer.data !== undefined && answer.data !== drawn) setDrawn(answer.data);
  // A table's rows stay a table until the series that follows them has come.
  const [table, setTable] = useState(false);
  if (state !== null && shape === 'rows' && table !== (state.presentation === 'table')) setTable(!table);
  // The answer says of its place what it is read of, a table's rows no presentation.
  const inPlace = key !== null && drawn !== undefined && placeKey(readState(stateOf(drawn.address))) === placeKey(readState(key));
  const [zoom, setZoom] = useState<Zoom>(null);
  if (state !== null && inPlace && !sameZoom(zoom, state.zoom)) setZoom(state.zoom);

  return {
    state,
    answer: drawn,
    table,
    relative: state?.relative ?? false,
    inPlace,
    zoom,
    changing: answer.isPlaceholderData || (written !== null && address.isPending),
    failure: failureOf(address) ?? failureOf(answer),
  };
}

/** The answer drawn: a series, or rows, and those as a table or not; and the state it is of. */
export interface Drawn {
  series: Series | undefined;
  rows: Rows | undefined;
  table: boolean;
  state: ViewState | null;
}

/** What the view draws. */
export function drawnBy({ answer, table }: Pick<DashboardView, 'answer' | 'table'>): Drawn {
  if (answer === undefined) return { series: undefined, rows: undefined, table, state: null };
  const series = 'points' in answer ? answer : undefined;
  return { series, rows: 'rows' in answer ? answer : undefined, table: table && series === undefined, state: readState(stateOf(answer.address)) };
}
