/**
 * What the dashboard reads as the API gives it, invented: a catalogue, and a dimension of one with a
 * test's own fields over it; a view saved, or one of the system's; an answer of the rows route, from
 * its measures and its rows; and the headings over one, which do nothing.
 */

import { vi } from 'vitest';
import type { Heads } from '@/hooks/use-measure-heads';
import type { Words } from '@/lib/dashboard/describe';
import type { Answer, Catalogue, SavedView } from '@/lib/dashboard/queries';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { measureKey, readState, type ViewState } from '@/lib/dashboard/state';

type Dimension = NonNullable<Catalogue['dimensions']>[number];
type Figure = NonNullable<Catalogue['figures']>[number];
type Answered = Rows['measures'][number];
type Row = Rows['rows'][number];

/** A dimension of Calls, whose row drills into nothing. */
export function dimension(key: string, group: Dimension['group'], over: Partial<Dimension> = {}): Dimension {
  return { key, label: key, group, line: `${key}'s line`, null: `(No ${key})`, facts: ['call'], values: null, one: null, many: null, next: null, next_null: null, next_held: null, base: null, focus: false, unit: null, ...over };
}

/** Its dimensions: the parts a project drills down through, and Source. */
export const DIMENSIONS: Catalogue = {
  part: 'dimensions',
  dimensions: [
    dimension('project', 'part', { label: 'Project', one: 'project', many: 'projects', facts: ['call', 'turn'], next: 'psession' }),
    dimension('psession', 'part', { label: 'Pilot session', one: 'Pilot session', many: 'Pilot sessions', facts: ['call', 'turn'], next: 'pturn' }),
    dimension('pturn', 'part', { label: 'Pilot turn', one: 'Pilot turn', many: 'Pilot turns', facts: ['call', 'turn'], next: 'conversation' }),
    dimension('conversation', 'part', { label: 'Conversation', one: 'conversation', many: 'conversations', next: 'call' }),
    dimension('call', 'part', { label: 'Call', one: 'call', many: 'calls' }),
    dimension('source', 'attribute', { label: 'Source', facts: ['call', 'turn'] }),
  ],
};

/** A figure of a fact's: dollars, which a color splits. */
export const figure = (key: string, label: string, fact: string, aggregate = 'sum'): Figure => ({
  key,
  label,
  fact,
  line: `${label}'s line`,
  format: 'usd',
  aggregate,
  aggregates: [],
  token_kinds: null,
  stacks: true,
});

/** Its measures: two facts' figures, of Calls and of Pilot turns, the grains they are taken over and a ratio. */
export const MEASURES: Catalogue = {
  part: 'measures',
  facts: [
    { key: 'call', label: 'Calls', counts: 'calls', grain: 'call' },
    { key: 'turn', label: 'Pilot turns', counts: 'turns', grain: 'pturn' },
  ],
  figures: [figure('cost', 'Cost', 'call'), figure('calls', 'Calls', 'call', 'count'), figure('turns', 'Pilot turns', 'turn', 'count'), figure('turn_time', 'Turn wall-clock', 'turn')],
  aggregates: [
    { key: 'sum', label: 'Sum', line: '' },
    { key: 'median', label: 'Median', line: '' },
    { key: 'count', label: 'Count', line: '' },
  ],
  grains: [
    { key: 'project', one: 'project', many: 'projects', figures: [], shows: [] },
    { key: 'psession', one: 'Pilot session', many: 'Pilot sessions', figures: [], shows: [] },
    { key: 'pturn', one: 'Pilot turn', many: 'Pilot turns', figures: [], shows: [] },
    { key: 'conversation', one: 'conversation', many: 'conversations', figures: [], shows: [] },
    { key: 'call', one: 'call', many: 'calls', figures: [], shows: [] },
  ],
  ratios: [{ key: 'per_call', label: 'Cost per call', line: 'The cost over the number of Calls', format: 'usd', origin: null, numerator: 'cost.sum', denominator: 'calls.count' }],
};

/** Its time: the ranges, and the quota weeks, the running one of 19 to 26 November 2026 first, the last cut short, with no Thursday in it. */
export const TIME: Catalogue = {
  part: 'time',
  zone: 'Europe/Amsterdam',
  ranges: [
    { key: 'today', label: 'Today', line: 'Today, from midnight' },
    { key: 'd2', label: 'Last 2 days', line: 'Yesterday and today' },
    { key: 'd7', label: 'Last 7 days', line: 'The last seven days, today among them' },
    { key: 'qw', label: 'This quota week', line: 'The running quota week' },
    { key: 'all', label: 'All time', line: 'All that is recorded' },
  ],
  quota_weeks: [
    { starts_at: '2026-11-19T10:00:00Z', ends_at: '2026-11-26T10:00:00Z', week: 47, year: 2026, starts_on: null, running: true },
    { starts_at: '2026-11-12T10:00:00Z', ends_at: '2026-11-19T10:00:00Z', week: 46, year: 2026, starts_on: null, running: false },
    { starts_at: '2026-11-05T10:00:00Z', ends_at: '2026-11-12T10:00:00Z', week: 45, year: 2026, starts_on: null, running: false },
    { starts_at: '2026-11-01T10:00:00Z', ends_at: '2026-11-05T10:00:00Z', week: null, year: null, starts_on: '2026-11-01', running: false },
  ],
};

/** A view a person saved under `name`, `state` its state; one of the system's by `system`. */
export function savedView(name: string, state: string, over: Partial<SavedView> = {}): SavedView {
  const id = name.toLowerCase().replaceAll(' ', '-');
  return { id, key: over.system === true ? id : null, name, address: `#dash/${state}`, note: null, origin: over.system === true ? 'pilot' : 'person', saved_at: '2026-11-20T09:00:00Z', system: false, ...over };
}

/** The catalogue's words, as the screen hands them down to a view's parts, its time not read. */
export const WORDS: Words = { dimensions: DIMENSIONS, measures: MEASURES, time: undefined };

/** `words` with a view opening on a project and on a Pilot session, as the catalogue says of the parts whose values have the focus's ring. */
export const withFocus = (words: Words): Words => ({
  ...words,
  dimensions: { ...words.dimensions!, dimensions: words.dimensions!.dimensions!.map((each) => ({ ...each, focus: ['project', 'psession'].includes(each.key) })) },
});

/** A measure of an answer's: dollars summed, which a color splits, with no median. */
export function answered(key: string, label: string, over: Partial<Answered> = {}): Answered {
  return { key, label, format: 'usd', aggregate: 'sum', grain: null, median: null, over: null, refused: null, stand_in: null, stacks: true, ...over };
}

/** A row of an answer's, a figure for each of its measures, each over one item, which opens nothing. */
export function row(key: string, label: string | null, values: Row['values'], over: Partial<Row> = {}): Row {
  return { key, label, at: null, values, n: values.map(() => 1), split: null, marks: null, marked: false, focus: false, next: null, conversation: null, ...over };
}

/** An answer by project, the All row the sum of its rows, sorted by its first measure, the largest first. */
export function answerOf(measures: Answered[], rows: Row[], over: Partial<Rows> = {}): Rows {
  const sums = (amounts: (each: Row) => (number | null)[]) => measures.map((_, j) => rows.reduce((sum, each) => sum + (amounts(each)[j] ?? 0), 0));
  return {
    address: `#dash/t=all&by=project&${measures.map(({ key }) => `m=${key}`).join('&')}&col=none`,
    look: [],
    notes: [],
    by: { key: 'project', label: 'Project', group: 'part' },
    measures,
    color: null,
    all: { values: sums(({ values }) => values), n: sums(({ n }) => n), split: null, marks: null },
    rows,
    sort: { column: measures[0].key, direction: 'desc' },
    total_rows: rows.length,
    window: null,
    zone: 'Europe/Amsterdam',
    ...over,
  };
}

/** An answer by project for the measures of `state`, in its sort: a row a name, its figures the ones `figures` has by the measures' keys. */
export function answerAt(state: ViewState, figures: Record<string, Record<string, number>>): Rows {
  const keys = state.measures.map(measureKey);
  const measures = state.measures.map((measure, j) =>
    answered(keys[j], keys[j], measure.kind === 'simple' ? { aggregate: measure.aggregate, format: measure.aggregate === 'count' ? 'count' : 'usd' } : { aggregate: null }),
  );
  const rows = Object.entries(figures).map(([name, of]) => row(name.toLowerCase(), name, keys.map((key) => of[key] ?? null)));
  return answerOf(measures, rows, state.sort === null ? {} : { sort: state.sort });
}

/** The headings over `answer`, each its measure's label, what they do as calls a test reads. */
export function headsOf(answer: Answer, over: Partial<Heads> = {}): Heads {
  const names = answer.measures.map(({ label }) => label);
  return {
    state: readState(answer.address),
    answer,
    sorted: 'sort' in answer ? answer.sort : null,
    names,
    titles: names,
    open: null,
    panel: () => null,
    toggle: vi.fn(),
    close: vi.fn(),
    dragged: null,
    layer: { current: null },
    sort: vi.fn(),
    remove: vi.fn(),
    press: vi.fn(),
    change: vi.fn(),
    filter: vi.fn(),
    ...over,
  };
}
