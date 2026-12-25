/**
 * The view card's head on the page (F163.2, F163.3, F163.7; the mockup's `by.js`, `starList`,
 * `byPanel` and `colorPanel`, and `view.js`, `renderPresentation`): By's list and Color's, and what
 * a pick of a By, a presentation or a color makes of the state. Pure, with no DOM; a dimension's
 * words are the catalogue's.
 *
 * By's list holds the parts and the attributes the catalogue gives, in its order, each with its
 * count of values in the view's scope once that has come; those with one value or none hide behind
 * one link, "n hidden", which unfolds them in place, muted, as a search finds them too; the By at
 * hand and a favorite never hide. Color's list is By's with no counts and none hidden, None and
 * Token kind under a rule after it: a color is a part, an attribute, the token's kind or none
 * (`backend/app/dashboard/reading.py`). In both a favorite rises to Favorites at the top, in the
 * list's own order; None takes no star.
 *
 * The presentation's control offers rows, the points in order where the By has an order dimension,
 * the scope over time, and a table; over time its grain stands beside it, one of the catalogue's
 * time dimensions, the first where a view turns to time.
 */

import type { Catalogue } from './queries';
import { isSeries, NO_ITEM, type ViewState } from './state';

type Dimensions = Catalogue | undefined;

/** The groups of By's list, which Color's holds too. */
const GROUPS = [
  ['part', 'Parts'],
  ['attribute', 'Attributes'],
] as const;

/** The color that splits Tokens alone, by the kind of token. */
const TOKEN_KIND = 'token_kind';

export interface Entry {
  /** The dimension's key, `token_kind`; none for Color's None. */
  key: string | null;
  label: string;
  /** What it is, its tooltip. */
  line: string | null;
  /** Its values in the view's scope; none until By's counts have come, and in Color's list. */
  count: number | null;
  /** It is the one the view has. */
  on: boolean;
  /** One that hides, shown muted where the list is unfolded or searched. */
  muted: boolean;
  /** It takes a star: all but None. */
  stars: boolean;
  starred: boolean;
}

export interface Group {
  /** Its heading; none for Color's None and Token kind, under a rule. */
  heading: string | null;
  entries: Entry[];
}

/** The list as drawn: its groups, those with no entry left out. */
interface Listed {
  groups: Group[];
  /** The entries behind "n hidden"; none where the list is unfolded or searched. */
  hidden: number;
}

/** Favorites first, the starred in the list's own order, then each group's entries that are not, those the search finds. */
function listed(groups: Group[], search: string): Group[] {
  const needle = search.trim().toLowerCase();
  const hit = (entry: Entry) => needle === '' || entry.label.toLowerCase().includes(needle);
  const favorites = groups.flatMap((group) => group.entries.filter((entry) => entry.starred && hit(entry)));
  return [{ heading: 'Favorites', entries: favorites }, ...groups.map((group) => ({ ...group, entries: group.entries.filter((entry) => !entry.starred && hit(entry)) }))].filter(
    (group) => group.entries.length > 0,
  );
}

const offered = (dimensions: Dimensions, group: string) => dimensions?.dimensions?.filter((dimension) => dimension.group === group) ?? [];

interface ByOptions {
  /** The By at hand. */
  by: string;
  /** The person's favorites in By's list, by key. */
  favourites: readonly string[];
  /** The counts come so far, by dimension. */
  counts: ReadonlyMap<string, number>;
  search: string;
  /** "n hidden" was pressed while the panel is open. */
  unfolded: boolean;
}

/** By's list. */
export function byList(dimensions: Dimensions, { by, favourites, counts, search, unfolded }: ByOptions): Listed {
  const starred = new Set(favourites);
  const groups = GROUPS.map(([group, heading]) => ({
    heading,
    entries: offered(dimensions, group).map((dimension): Entry => {
      const count = counts.get(dimension.key) ?? null;
      const on = dimension.key === by;
      const favourite = starred.has(dimension.key);
      return { key: dimension.key, label: dimension.label, line: dimension.line, count, on, muted: count !== null && count <= 1 && !on && !favourite, stars: true, starred: favourite };
    }),
  }));
  const open = unfolded || search.trim() !== '';
  const hidden = groups.reduce((sum, group) => sum + group.entries.filter((entry) => entry.muted).length, 0);
  const shown = open ? groups : groups.map((group) => ({ ...group, entries: group.entries.filter((entry) => !entry.muted) }));
  return { groups: listed(shown, search), hidden: open ? 0 : hidden };
}

interface ColorOptions {
  /** The color at hand, none for None. */
  color: string | null;
  /** The person's favorites in Color's list, by key. */
  favourites: readonly string[];
  search: string;
}

/** Color's list. */
export function colorList(dimensions: Dimensions, { color, favourites, search }: ColorOptions): Group[] {
  const starred = new Set(favourites);
  const entry = (key: string | null, label: string, line: string | null): Entry => ({
    key,
    label,
    line,
    count: null,
    on: key === color,
    muted: false,
    stars: key !== null,
    starred: key !== null && starred.has(key),
  });
  return listed(
    [
      ...GROUPS.map(([group, heading]) => ({ heading, entries: offered(dimensions, group).map((dimension) => entry(dimension.key, dimension.label, dimension.line)) })),
      { heading: null, entries: [entry(null, 'None', 'No color: a bar is not split'), entry(TOKEN_KIND, 'Token kind', 'Splits Tokens alone, by the kind of token')] },
    ],
    search,
  );
}

/** The words a view's color reads in: None, Token kind, else its dimension's label. */
export function colorWords(dimensions: Dimensions, color: string | null): string {
  if (color === null) return 'None';
  if (color === TOKEN_KIND) return 'Token kind';
  return dimensions?.dimensions?.find((dimension) => dimension.key === color)?.label ?? color;
}

type Presentation = ViewState['presentation'];

/** A choice of the presentation's control, or of the grain's beside it. */
interface Choice<T extends string> {
  value: T;
  label: string;
  /** What it draws, its tooltip. */
  title: string;
}

/** The grains' short names; a time dimension with none here takes its own. */
const GRAINS: Record<string, string> = { qweek: 'Week', day: 'Day', weekday: 'Weekday', hod: 'Hour' };

/** The grains of a view over time: the catalogue's time dimensions, in its order. */
export const grainsOverTime = (dimensions: Dimensions): Choice<string>[] =>
  offered(dimensions, 'time').map((dimension) => ({ value: dimension.key, label: GRAINS[dimension.key] ?? dimension.label, title: dimension.line }));

/** What the presentation's control offers the view: in order only where the By has an order. */
export function presentations(state: ViewState, dimensions: Dimensions): Choice<Presentation>[] {
  const by = dimensions?.dimensions?.find((dimension) => dimension.key === state.by);
  const label = by?.label ?? state.by;
  const ordered = offered(dimensions, 'order').some((dimension) => dimension.base === state.by);
  return [
    { value: 'rows', label: 'Rows', title: `A row per ${label}` },
    ...(ordered ? [{ value: 'order', label: 'In order', title: `The ${by?.many ?? label} as points in order, with the rolling median and its band` } as const] : []),
    ...(offered(dimensions, 'time').length > 0 ? [{ value: 'time', label: 'Over time', title: 'The scope over time, stacked by the color' } as const] : []),
    { value: 'table', label: 'Table', title: 'The rows as a table, with every measure’s n' },
  ];
}

/**
 * The view By `by`: the sort let go, and the drawer's row, its item and the call selected in it; a
 * series in order where `by` has no order dimension, and lanes where it is no part, falling back to
 * rows, a series in order reading its first order dimension.
 */
export function byPicked(state: ViewState, by: string, dimensions: Dimensions): ViewState {
  const all = dimensions?.dimensions ?? [];
  const ordered = all.some((dimension) => dimension.group === 'order' && dimension.base === by);
  const part = all.find((dimension) => dimension.key === by)?.group === 'part';
  const shown =
    (state.presentation === 'order' && !ordered) || (state.presentation === 'lanes' && !part)
      ? ({ presentation: 'rows', axis: null } as const)
      : state.presentation === 'order'
        ? { axis: null }
        : {};
  return { ...state, ...shown, ...NO_ITEM, by, sort: null, itemGrain: null };
}

/**
 * The view presented as `presentation`, over time by its first grain: the drawer's row, its item and
 * its call let go, and the sort with them where a series is entered or left, which asks another
 * dimension than the By.
 */
export function presented(state: ViewState, presentation: Presentation, dimensions: Dimensions): ViewState {
  const next: ViewState = { ...state, ...NO_ITEM, presentation, axis: presentation === 'time' ? offered(dimensions, 'time')[0].key : null };
  return isSeries(state) || isSeries(next) ? { ...next, sort: null } : next;
}

/** The view over time by the grain `grain`, the sort let go, and the drawer's row, its item and its call. */
export const grained = (state: ViewState, grain: string): ViewState => ({ ...state, ...NO_ITEM, axis: grain, sort: null });

/** The view colored by `color`, none for None: the color's values lit let go with it. */
export const colored = (state: ViewState, color: string | null): ViewState => ({ ...state, color, lit: null });
