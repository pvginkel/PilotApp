/**
 * A view's scope on the page (F162.3, F162.4; the mockup's `main.js`, `drillPatch`, `pushPatch`,
 * `jumpTo` and `backTo`, and `scope.js`, `renderDrill` and `chipParts`): what a click on a row of the
 * By drills into, what a step back up the drill path goes back to, and the words of the path's
 * levels and of a chip. Pure, with no DOM; a dimension's words are the catalogue's, a value's label
 * the caller's.
 *
 * A row drills into its value with the By moving to what the answer says the row opens, its `next`
 * (`backend/app/dashboard/opens.py`): it hangs on the value and on the view's time, a project's row
 * opening its widest kind of work where it holds one then, else its Pilot sessions. A part's row is a
 * level pushed onto the drill stack, a level of a dimension the stack holds already replacing it and
 * the levels under it. Each level keeps what was asked on screen as it was drilled into
 * (`drilledFrom`): the By, or a series' axis, its order dimension or its grain. An attribute's row is
 * a chip that keeps its value, in place of a plain one on it. A drill from a series lands on rows
 * (F163.3). A Call's row opens no By, and drills into nothing here: its conversation is read in the
 * drawer (`reader.ts`).
 *
 * In a series in order a point drills as its part's row does, and in any series an item's dot into the
 * item, a level of the item's part. A point over time is a span of time and opens no By: a quota
 * week's or a day's sets the view's time to itself and steps the grain down, and one whose value comes
 * round again, a weekday's or an hour's, is a chip that keeps it, on rows (`timed`, the data tools'
 * `backend/app/dashboard/drill.py`).
 *
 * A step back up to a level, or to All, drops the levels under it and puts back the By and the
 * presentation the next level was drilled from, the next level's own part where the level does not say
 * its By. One drilled from a series over time says its grain alone, and the item may be of another part
 * than the By, which plays no part in that series: the By is then what the levels left open by the
 * catalogue, the mockup's `underStack`. A drill and a step back up leave the sort at its default and
 * let go the drawer's row, its item and the call selected in it.
 */

import { measureWords, type Words } from './describe';
import type { Catalogue } from './queries';
import { readIn } from './reader';
import { isSeries, NO_ITEM, readState, writeState, type Chip, type Level, type ViewState } from './state';

type Dimensions = Catalogue | undefined;

const dimensionOf = (dimensions: Dimensions, key: string) => dimensions?.dimensions?.find((dimension) => dimension.key === key);

/** The first order dimension along the part `by`, the one a view in order reads where it names none. */
const firstOrder = (dimensions: Dimensions, by: string) => dimensions?.dimensions?.find((dimension) => dimension.group === 'order' && dimension.base === by)?.key;

/** What of a state says where its rows and its points lead. */
const placed = (state: ViewState) => JSON.stringify([state.time, state.by, state.levels, isSeries(state) && [state.presentation, state.axis]]);

/** Whether the rows and the points of the answer at `address` lead on from the view at `state`: it is of its By, its time, its drill and, where it is a series, its presentation and its axis. */
export const leadsFrom = (address: string, state: ViewState): boolean => placed(readState(address)) === placed(state);

/** What was asked on screen: over time its grain, in order its order dimension, else the By. */
export function asked(state: ViewState, dimensions: Dimensions): string {
  if (state.presentation === 'time') return state.axis ?? state.by;
  if (state.presentation === 'order') return state.axis ?? firstOrder(dimensions, state.by) ?? state.by;
  return state.by;
}

/** What a drill and a step back up let go of; the chart's window goes with the place they leave (`window.ts`). */
const LET_GO = { ...NO_ITEM, sort: null, itemGrain: null } as const;

/** The view on rows where it is a series, else as it is presented. */
const onRows = (state: ViewState): Pick<ViewState, 'presentation' | 'axis'> => (isSeries(state) ? { presentation: 'rows', axis: null } : { presentation: state.presentation, axis: state.axis });

/** The view's chips with one that keeps `value` of `dimension`, in place of a plain one on it. */
function keeping({ chips }: ViewState, dimension: string, value: string | null): Chip[] {
  const others = chips.filter((chip) => !(chip.kind === 'pin' && chip.dimension === dimension && !chip.negated && !chip.marked));
  return [...others, { kind: 'pin', dimension, values: [value], negated: false, marked: false }];
}

/** The view with the level of the part `part` at `value` pushed, `next` the By it opens. */
function pushed(state: ViewState, part: string, value: string | null, next: string, dimensions: Dimensions): ViewState {
  const held = state.levels.findIndex((level) => level.dimension === part);
  const levels = [...(held < 0 ? state.levels : state.levels.slice(0, held)), { dimension: part, value, drilledFrom: asked(state, dimensions) }];
  return { ...state, ...LET_GO, ...onRows(state), levels, by: next };
}

/** The view drilled into the By's value `value`, none for the row with none, `next` the By its row opens; none where it opens none. */
export function drilled(state: ViewState, value: string | null, next: string | null, dimensions: Dimensions): ViewState | null {
  const by = dimensionOf(dimensions, state.by);
  if (by === undefined || next === null) return null;
  if (by.group === 'part') return pushed(state, by.key, value, next, dimensions);
  return { ...state, ...LET_GO, ...onRows(state), chips: keeping(state, by.key, value), by: next };
}

/** The view drilled into the item `value` of the part `part`, a series' dot, `next` the By it opens; none where it opens none, as a Call. */
export const intoItem = (state: ViewState, part: string, value: string, next: string | null, dimensions: Dimensions): ViewState | null =>
  next === null ? null : pushed(state, part, value, next, dimensions);

/** The view a click on the point of `value` gives in a series over time; none before the catalogue's dimensions have come. */
export function timed(state: ViewState, value: string, dimensions: Dimensions): ViewState | null {
  const grain = dimensionOf(dimensions, asked(state, dimensions));
  if (grain === undefined) return null;
  switch (grain.unit) {
    case 'quota_week':
      return { ...state, ...LET_GO, time: { kind: 'weeks', starts: [value] }, axis: grain.next };
    case 'day':
      return { ...state, ...LET_GO, time: { kind: 'between', start: value, end: value }, axis: grain.next };
    case null:
      return { ...state, ...LET_GO, ...onRows(state), chips: keeping(state, grain.key, value) };
    default: {
      const unknown: never = grain.unit;
      return unknown;
    }
  }
}

/** The part a view with no level is By where nothing else says it. */
const TOP = 'project';

/** The By `levels` leave open: what the catalogue says the last one's value opens, the top part with none. */
function opened(levels: readonly Level[], dimensions: Dimensions): string {
  const last = levels.at(-1);
  if (last === undefined) return TOP;
  const part = dimensionOf(dimensions, last.dimension);
  return (last.value === null ? part?.next_null : null) ?? part?.next ?? last.dimension;
}

/** The view stepped back up to its level `index`, or with -1 to All: as it was right after drilling into it. */
export function upTo(state: ViewState, index: number, dimensions: Dimensions): ViewState {
  const levels = state.levels.slice(0, index + 1);
  const left = state.levels[index + 1];
  const from = dimensionOf(dimensions, left.drilledFrom ?? left.dimension);
  if (from?.group === 'order' && from.base !== null) {
    const axis = firstOrder(dimensions, from.base) === from.key ? null : from.key;
    return { ...state, ...LET_GO, levels, by: from.base, presentation: 'order', axis };
  }
  if (from?.group === 'time') return { ...state, ...LET_GO, levels, by: opened(levels, dimensions), presentation: 'time', axis: from.key };
  return { ...state, ...LET_GO, levels, by: left.drilledFrom ?? left.dimension };
}

/** The view without its chip `index`: the drawer's row, its item and its call let go. */
export const unchipped = (state: ViewState, index: number): ViewState => ({ ...state, ...NO_ITEM, itemGrain: null, chips: state.chips.filter((_, at) => at !== index) });

/**
 * Each level's words in the drill path, from its value's label: a label that places its value
 * ("030_self_hosting_bugs · PilotApp to GA") says in the path only the parts of it no level before
 * it said, and all of them where none is new.
 */
export function pathWords(labels: readonly string[]): string[] {
  const said = new Set<string>();
  return labels.map((label) => {
    const parts = label.split(' · ');
    const fresh = parts.filter((part) => !said.has(part));
    parts.forEach((part) => said.add(part));
    return (fresh.length > 0 ? fresh : parts).join(' · ');
  });
}

const SIGNS = { gt: '>', ge: '≥', lt: '<', le: '≤' } as const;

/** A dimension's value in words, its label; none for the row with none. */
export type LabelOf = (dimension: string, value: string | null) => string;

/** A dimension's value the scope shows, and the state its label is looked up in. */
export interface Named {
  dimension: string;
  value: string | null;
  scope: string;
}

/** A state of the view's time alone, and of `levels`. */
const scopeOf = (state: ViewState, levels: readonly Level[]) => writeState({ ...readState('t=qw'), time: state.time, levels });

/** The drill path's level `index`, looked up in the view's time and the levels down to it, among whose rows its value always is. */
export function levelNamed(state: ViewState, index: number): Named {
  const { dimension, value } = state.levels[index];
  return { dimension, value, scope: scopeOf(state, state.levels.slice(0, index + 1)) };
}

/**
 * The values the scope shows: the drill path's levels' (`levelNamed`), and the chips', looked up in
 * the view's time alone, since a chip may name a value the drill or another chip leaves out.
 */
export function valuesNamed(state: ViewState): Named[] {
  const time = scopeOf(state, []);
  return [
    ...state.levels.map((_, index) => levelNamed(state, index)),
    ...state.chips.flatMap((chip) => (chip.kind === 'pin' ? chip.values.map((value) => ({ dimension: chip.dimension, value, scope: time })) : [])),
  ];
}

/** The focus of a series, whose label names it there, looked up in the view's time alone; none in any other view, which names it nowhere. */
export const focusNamed = (state: ViewState): Named[] =>
  state.focus === null || !isSeries(state) ? [] : [{ dimension: state.focus.dimension, value: state.focus.key, scope: scopeOf(state, []) }];

/** The part an event's kind is a value of, and the grain of the events, no part, whose items' keys open on their kind. */
const EVENT_KIND = 'event_kind';
const EVENT = 'event';

/** What names the item opened in the drawer: the item, or an event's kind. */
export const openedNamed = ({ grain, key }: NonNullable<ViewState['item']>): Pick<Named, 'dimension' | 'value'> =>
  grain === EVENT && key !== null ? { dimension: EVENT_KIND, value: key.slice(0, key.indexOf(':')) } : { dimension: grain, value: key };

/** The dimension the drawer's row is a value of: over time the grain, else the By, in order too, whose points are its values. */
export const rowDimension = (state: ViewState): string => (state.presentation === 'time' ? state.axis! : state.by);

/** What the open drawer's head names, the row it lists and the item opened in it, looked up in the view's time alone; none while it is closed, nor while it reads a conversation, whose reading names it. */
export function drawerNamed(state: ViewState): Named[] {
  if (!state.drawer || readIn(state) !== null) return [];
  const scope = scopeOf(state, []);
  return [
    ...(state.selected === null ? [] : [{ dimension: rowDimension(state), value: state.selected.value, scope }]),
    ...(state.item === null ? [] : [{ ...openedNamed(state.item), scope }]),
  ];
}

/**
 * A chip's words, in four parts: what it is on, its "is not" where it is negated, what it names,
 * and how many more values it names than it shows, past three ("2 more"); and every value, for its
 * tooltip, where it names more than one.
 */
interface ChipWords {
  on: string;
  not: string;
  what: string;
  more: string;
  all: string | null;
}

/** The noun of one item of a measure's grain, its fact's own where it names none. */
export function eachOf(measure: Extract<Chip, { kind: 'items' }>['measure'], words: Words): string {
  const part = words.measures;
  const grain = measure.grain ?? part?.facts?.find((fact) => fact.key === part.figures?.find((figure) => figure.key === measure.figure)?.fact)?.grain;
  return part?.grains?.find((each) => each.key === grain)?.one ?? grain ?? measure.figure;
}

export function chipWords(chip: Chip, label: LabelOf, words: Words): ChipWords {
  switch (chip.kind) {
    case 'outliers':
      return { on: 'By rows: outliers', not: '', what: '', more: '', all: null };
    case 'rows':
      return { on: `By rows: ${measureWords(chip.measure, words)} ${SIGNS[chip.operator]} ${chip.number}`, not: '', what: '', more: '', all: null };
    case 'items': {
      const each = eachOf(chip.measure, words);
      const figure = words.measures?.figures?.find((one) => one.key === chip.measure.figure)?.label ?? chip.measure.figure;
      return { on: `Each ${each}`, not: chip.negated ? 'not' : '', what: `: ${figure} ${SIGNS[chip.operator]} ${chip.number}`, more: '', all: null };
    }
    case 'pin': {
      const on = dimensionOf(words.dimensions, chip.dimension)?.label ?? chip.dimension;
      const not = chip.negated ? 'is not' : '';
      const values = chip.values.map((value) => label(chip.dimension, value));
      const many = values.length > 3;
      return {
        on,
        not,
        what: `: ${(many ? values.slice(0, 2) : values).join(', ')}`,
        more: many ? `${values.length - 2} more` : '',
        all: values.length > 1 ? `${on}${not ? ` ${not}` : ''}: ${values.join(', ')}` : null,
      };
    }
    default: {
      const unknown: never = chip;
      return unknown;
    }
  }
}

/** A chip's words as one line. */
export function chipText({ on, not, what, more }: ChipWords): string {
  return `${on}${not ? ` ${not}` : ''}${what}${more ? `, ${more}` : ''}`;
}

/** The longest name a quick filter takes (`backend/app/schemas/dashboard_store.py`, `NAME`). */
export const QUICK_FILTER_NAME_LENGTH = 60;

/** A quick filter's name filled with its chip's words: within the length the server takes, cut with … where they run past it. */
export function quickFilterName(words: string): string {
  const letters = Array.from(words);
  return letters.length <= QUICK_FILTER_NAME_LENGTH ? words : `${letters.slice(0, QUICK_FILTER_NAME_LENGTH - 1).join('').trimEnd()}…`;
}

/** What a chip does, for its tooltip. */
export function chipDoes(chip: Chip): string {
  switch (chip.kind) {
    case 'outliers':
      return `The By's rows whose first measure is an outlier among them: ${chip.marked ? 'they are marked' : 'the other rows are dropped'}`;
    case 'rows':
      return `A threshold on the By's rows: ${chip.marked ? 'the rows that pass are marked' : 'the rows that fail it are dropped'}`;
    case 'items':
      return `A condition on each item, its figure over all its rows: ${chip.marked ? 'the rows that hold one that passes are marked' : `only the items that ${chip.negated ? 'fail' : 'pass'} it are in scope`}`;
    case 'pin':
      if (chip.marked) return 'Marks: it filters nothing, and what it names is highlighted';
      return chip.negated ? 'Filters: what it names is left out of scope' : 'Filters: only what it names is in scope';
    default: {
      const unknown: never = chip;
      return unknown;
    }
  }
}
