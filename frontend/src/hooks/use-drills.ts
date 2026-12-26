/**
 * What a click on the view drawn leads to (F162.3, F163.3): a row of the By's into its value, a point of a
 * series into its value or its span of time, an item's dot into the item (`lib/dashboard/scope.ts`), each a
 * new entry, the label of what it was drilled into known by what was drawn. A Call's row and its dot open the
 * reader on its conversation at it (F165.2; `use-call-reads.ts`), and the row of the Turns standing in for
 * their Calls leads nowhere. A click leads only where the answer drawn is of the view at hand: of its By, its
 * time, its drill and the way it is presented, since an answer drawn while the next one is on its way says
 * what its own rows open.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import type { CallReads } from '@/hooks/use-call-reads';
import { catalogueQuery, knowLabel, stateOf, type Answer } from '@/lib/dashboard/queries';
import { asked, drilled, intoItem, rowDimension, timed } from '@/lib/dashboard/scope';
import type { Series } from '@/lib/dashboard/series-layout';
import { isSeries, readState, type ViewState } from '@/lib/dashboard/state';

type Point = Series['points'][number];
type Item = NonNullable<Series['measures'][number]['dots']>[number];

/** What a click on a series does. */
export interface SeriesDrill {
  point: (point: Point) => void;
  /** An item of the part `part`, its dot in the point `point`. */
  item: (part: string, item: Item, point: Point) => void;
}

/** What a click on a row, by its place in the answer, does; none for one that leads nowhere. */
export type RowsDrill = (index: number) => (() => void) | null;

export interface Drills {
  rows: RowsDrill | undefined;
  series: SeriesDrill | undefined;
}

const NONE: Drills = { rows: undefined, series: undefined };

/** What of a state says where its rows and its points lead. */
const placed = (state: ViewState) => JSON.stringify([state.time, state.by, state.levels, isSeries(state) && [state.presentation, state.axis]]);

/** The clicks of `answer`, drawn for the view `state`, moved by `place`, its Calls read by `calls`. */
export function useDrills(state: ViewState | null, answer: Answer | undefined, place: (next: ViewState) => void, calls: CallReads): Drills {
  const queryClient = useQueryClient();
  const dimensions = useQuery(catalogueQuery('dimensions')).data;
  if (state === null || answer === undefined || placed(readState(stateOf(answer.address))) !== placed(state)) return NONE;

  /** The view moved to `next`, where there is one, into the value `value` of `dimension`. */
  const into = (next: ViewState | null, dimension: string, value: string | null, label: string | null) => {
    if (next === null) return;
    if (value !== null) knowLabel(queryClient, dimension, value, label);
    place(next);
  };
  if ('rows' in answer) {
    return {
      ...NONE,
      rows: (index) => {
        const { key, next, label, conversation } = answer.rows[index];
        const value = key === null ? null : String(key);
        if (conversation !== null) {
          return () => {
            knowLabel(queryClient, state.by, value!, label);
            calls.read(value!, Number(key), conversation);
          };
        }
        return next === null ? null : () => into(drilled(state, value, next, dimensions), state.by, value, label);
      },
    };
  }
  return {
    ...NONE,
    series: {
      point: ({ key, next, label }) => {
        const value = String(key);
        if (answer.presentation === 'time') into(timed(state, value, dimensions), asked(state, dimensions), value, label);
        else into(drilled(state, value, next, dimensions), state.by, value, label);
      },
      item: (part, { key, next, label }, point) => {
        if (next === null) {
          knowLabel(queryClient, rowDimension(state), String(point.key), point.label);
          calls.read(String(point.key), Number(key), null);
        } else into(intoItem(state, part, String(key), next, dimensions), part, String(key), label);
      },
    },
  };
}
