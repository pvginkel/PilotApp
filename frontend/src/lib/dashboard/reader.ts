/**
 * A conversation in the reader (F165.2 to F165.4; the mockup's `reader.js`), which the drawer shows in
 * place of a list where the item opened is one (`it=conversation,<id>`): where a state opens it and the
 * list behind it; what its rail and its calls' bars say of each call, and its facts, from the calls'
 * answer, every call over all time in the file's order. Its texts are an answer of their own, the
 * collector's (`readingQuery`), of which the head's name and what stands for texts that cannot be read are
 * here, and the texts themselves in `reader-texts.ts`.
 *
 * Before a call stand its day, where it is another than the call's before it, and the wait it ended, where
 * that is long. *Took* runs from a call's sending to its completion, *Waited* from the completion of the
 * call before it to its own sending: the two never overlap (`docs/dashboard.md`), and a call with no
 * sending time has no *Took*. Pure, with no DOM.
 */

import type { components } from '@/lib/api/generated/types';
import { dayTimeSeconds, wall } from './dates';
import { figure, whole } from './figures';
import type { ViewState } from './state';
import { dayWords, startedWords, WEEKDAYS, weekdayOf } from './time';

export type Calls = components['schemas']['CallsResponseSchema.ac264a0'];
export type Call = Calls['calls'][number];
export type Reading = components['schemas']['ReadingResponseSchema.ac264a0'];
type CallEvent = Call['events'][number];

/** What the calls' answer says every one of them by: its figures, the dimensions shown and its zone. */
export type CallColumns = Pick<Calls, 'figures' | 'shows' | 'zone'>;

/** The grain of the conversations. */
const CONVERSATION = 'conversation';

/** The wait between two calls that has a line of its own, in seconds. */
const LONG_WAIT = 300;

/** The kind of the event of a wait past the cache's lifetime, which the wait's own line says. */
const PAST_TTL = 'past_ttl';

// ------------------------------------------------------------------ the state

/** The conversation the drawer of `state` reads; none where it lists items, and while it is closed. */
export const readIn = ({ drawer, item }: ViewState): string | null => (drawer && item?.grain === CONVERSATION ? item.key : null);

/** The call selected in the conversation the drawer of `state` reads; none where none is. */
export const selectedIn = (state: ViewState): number | null => (readIn(state) === null ? null : state.call);

/** The drawer reading `conversation` at its call `call`, or at none; the row and the grain it listed kept, for the way back. */
export const reading = (state: ViewState, conversation: string, call: number | null): ViewState => ({ ...state, drawer: true, item: { grain: CONVERSATION, key: conversation }, call });

/** The same from the row or the point `selected`, whose items the way back then lists at the view's own grain. */
export const readingFrom = (state: ViewState, selected: string, conversation: string, call: number): ViewState => ({ ...reading(state, conversation, call), selected: { value: selected }, itemGrain: null });

// ------------------------------------------------------------------ the calls

/** A call as the rail and the conversation place it. */
export interface PlacedCall {
  call: Call;
  /** Its day, before the first call of each. */
  day: string | null;
  /** The wait it ended, where that is long; and whether it outlived the cache, which the wait's line then says. */
  wait: string | null;
  past: boolean;
  /** Its time of day to the minute; and whether the call before it has the same. */
  time: string;
  same: boolean;
}

const pad = (value: number) => String(value).padStart(2, '0');

/** A length in words: "40 s", "12 min", "2 h 10 min", "3 days". */
export function lengthWords(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 1) return `${Math.round(seconds)} s`;
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return minutes % 60 > 0 && hours < 10 ? `${hours} h ${minutes % 60} min` : `${hours} h`;
  return `${Math.round(hours / 24)} days`;
}

/** The figure `key` of a call; none where it has none. */
function valueOf({ figures }: Pick<CallColumns, 'figures'>, { values }: Call, key: string): number | null {
  const at = figures.findIndex((each) => each.key === key);
  return at < 0 ? null : values[at];
}

/** What a call says of the dimension `key`, in words; none where it has no value of it. */
function saidOf({ shows }: Pick<CallColumns, 'shows'>, { shown }: Call, key: string): string | null {
  const at = shows.findIndex((each) => each.key === key);
  return at < 0 || shown[at].key === null ? null : (shown[at].label ?? String(shown[at].key));
}

/** The conversation's calls, each in its place. */
export function placed(calls: Calls, now: Date = new Date()): PlacedCall[] {
  let before: { day: string; time: string } | null = null;
  return calls.calls.map((call): PlacedCall => {
    const at = call.first!;
    const shown = wall(new Date(at), calls.zone);
    const day = `${WEEKDAYS[weekdayOf(shown)]} ${dayWords(at, calls.zone, now)}`;
    const time = `${pad(shown.hour)}:${pad(shown.minute)}`;
    const waited = valueOf(calls, call, 'waited');
    const wait = waited !== null && waited >= LONG_WAIT ? lengthWords(waited) : null;
    const newDay = day !== before?.day;
    const line = { call, day: newDay ? day : null, wait, past: wait !== null && call.events.some(({ kind }) => kind === PAST_TTL), time, same: !newDay && time === before?.time };
    before = { day, time };
    return line;
  });
}

/** What a call did, as the labeller classes it. */
export const classOf = (columns: CallColumns, call: Call): string => saidOf(columns, call, 'call_class') ?? '';

export const costOf = (columns: CallColumns, call: Call): string => figure('usd', valueOf(columns, call, 'cost'));

/** A model without the name every one of them begins with, and its effort: "opus-4-5 high". */
const modelOf = (columns: CallColumns, call: Call): string =>
  [saidOf(columns, call, 'model')?.replace(/^claude-/, ''), saidOf(columns, call, 'effort')].filter((part) => part != null).join(' ');

/** A figure of a call's bar: what it is, in words, and what it says for its tooltip. */
interface BarFigure {
  name: string;
  words: string;
  title: string;
}

/** A time taken, to a tenth of a second where it is short. */
const secondsWords = (value: number) => (value < 10 ? `${value.toFixed(1)}s` : figure('seconds', value));

/** A call's bar: its time to the second, exactly for its tooltip, its model, and its figures, those it has none of left out. */
export function barOf(columns: CallColumns, call: Call): { time: string; exact: string; model: string; figures: BarFigure[] } {
  const exact = dayTimeSeconds(call.first!, columns.zone);
  const took = valueOf(columns, call, 'took');
  const waited = valueOf(columns, call, 'waited');
  const tokens = columns.figures.findIndex(({ key }) => key === 'tokens');
  const output = columns.figures[tokens]?.kinds?.indexOf('output') ?? -1;
  return {
    time: exact.slice(-'HH:MM:SS'.length),
    exact,
    model: modelOf(columns, call),
    figures: [
      { name: 'Cost', words: costOf(columns, call), title: 'What the call cost' },
      ...(took === null ? [] : [{ name: 'Took', words: secondsWords(took), title: 'From the call’s sending to its completion' }]),
      ...(waited === null ? [] : [{ name: 'Waited', words: secondsWords(waited), title: 'From the completion of the call before it to its own sending' }]),
      { name: 'Context', words: figure('tokens', valueOf(columns, call, 'ctx')), title: 'The tokens the call read: its input, the cache written and the cache read' },
      { name: 'Output', words: figure('tokens', call.kinds[tokens]?.[output] ?? null), title: 'The tokens the model wrote, its thinking among them' },
    ],
  };
}

// ------------------------------------------------------------------ what went wrong

/** The kind of a tool's error, which no event says: the rail and the bar tell it beside the events. */
export const TOOL_ERROR = 'tool_error';

/** What happened in a call, an event or a tool's error; those that read alike have one sign for them all. */
interface WentWrong {
  kind: string;
  isError: boolean;
  words: string;
}

/** What an event says beside its kind: its detail, or a cache miss's cost and cause. */
function detailOf(columns: CallColumns, call: Call, { kind, detail }: CallEvent): string {
  const miss = kind === 'cache_miss' ? [figure('usd', valueOf(columns, call, 'miss_cost')), saidOf(columns, call, 'miss_cause')] : [];
  const { qualifier, tool, characters, denial, command, trigger, model } = detail;
  return [...miss, qualifier, tool, characters === null ? null : `${figure('tokens', characters)} characters`, denial, command, trigger, model].filter((part) => part !== null).join(', ');
}

/** What happened told once, how often each past once, the errors first, else as it came. */
function told(happened: readonly WentWrong[]): WentWrong[] {
  const held = new Map<string, WentWrong & { count: number }>();
  for (const each of happened) {
    const key = `${each.kind} ${each.words}`;
    held.set(key, { ...each, count: (held.get(key)?.count ?? 0) + 1 });
  }
  return [...held.values()]
    .sort((one, other) => Number(other.isError) - Number(one.isError))
    .map(({ kind, isError, words, count }) => ({ kind, isError, words: count > 1 ? `${words} ×${whole(count)}` : words }));
}

/** What went wrong in a call, as its rail line signs it: each kind once, `failed` its tools that failed (`failedTools`) one more. */
export const signsOf = ({ events }: Call, failed: readonly string[]): WentWrong[] =>
  told([...events.map(({ kind, is_error, label }) => ({ kind, isError: is_error, words: label })), ...failed.map(() => ({ kind: TOOL_ERROR, isError: true, words: 'Tool error' }))]);

/** The same as its bar says it, each with its detail; not the wait past the cache's lifetime where the line over the bar says it, `past`. */
export const wrongsOf = (columns: CallColumns, call: Call, past: boolean, failed: readonly string[]): WentWrong[] =>
  told([
    ...call.events
      .filter(({ kind }) => !past || kind !== PAST_TTL)
      .map((event) => {
        const detail = detailOf(columns, call, event);
        return { kind: event.kind, isError: event.is_error, words: detail === '' ? event.label : `${event.label}: ${detail}` };
      }),
    ...failed.map((tool) => ({ kind: TOOL_ERROR, isError: true, words: `Tool error: ${tool}` })),
  ]);

// ------------------------------------------------------------------ the conversation

/** The conversation's facts: its calls, their cost, when it ran and for how long, and its models, of those the reader holds where it has more. */
export function factsOf(calls: Calls, now: Date = new Date()): string[] {
  const held = calls.calls;
  if (held.length === 0) return ['No calls'];
  const [from, to] = [held[0].first!, held.at(-1)!.first!];
  const cost = held.reduce((sum, call) => sum + (valueOf(calls, call, 'cost') ?? 0), 0);
  const day = (at: string) => dayWords(at, calls.zone, now);
  const end = startedWords(to, calls.zone, now);
  const models = [...new Set(held.map((call) => modelOf(calls, call)))].filter((model) => model !== '');
  const count = `${whole(calls.total)} ${calls.total === 1 ? 'call' : 'calls'}`;
  const spent = figure('usd', cost);
  return [
    count,
    held.length < calls.total ? `${spent} in the first ${whole(held.length)}` : spent,
    `${startedWords(from, calls.zone, now)} → ${day(from) === day(to) ? end.slice(-5) : end}`,
    lengthWords((Date.parse(to) - Date.parse(from)) / 1000),
    ...(models.length === 0 ? [] : [models.length > 2 ? `${models.length} models` : models.join(', ')]),
  ];
}

/** What stands over what followed the last call, of those the reader holds where it has more. */
export const afterWords = ({ calls, total }: Calls): string => (calls.length < total ? 'After the last call shown' : 'After the last call');

/** Where the reader stopped short of the conversation's end; none where it holds it whole. */
export const stopWords = ({ calls, total }: Calls): string | null => (calls.length < total ? `Only the first ${whole(calls.length)} of its ${whole(total)} calls are shown` : null);

/** That the conversation's texts come as they open, and how much there is of them, where they add up to more than comes at once (F154.7); none where they are all here, or are not served. */
export const cutWords = ({ whole: all, characters }: Reading): string | null =>
  all === false ? `It holds ${(characters! / 1_000_000).toFixed(1)} million characters: a long block loads the rest of its text as it opens` : null;

/** What stands in the texts' place where there are none to read; none where the reading was served. */
export function unreadWords({ status, why }: Reading): string | null {
  switch (status) {
    case 'served':
      return null;
    case 'gone':
      return 'The transcript is gone from the collector’s home, so its texts cannot be read. The calls and their figures are Pilot’s record.';
    case 'refused':
      return `The texts cannot be read: ${why}.`;
    default: {
      const unknown: never = status;
      return unknown;
    }
  }
}
