/**
 * A conversation in the reader, invented: a call as the calls' answer has it, bare or with its figures and
 * what happened in it, and that answer; its reading; a call's texts as the reading serves them, a block at a
 * time, with the length of one the server cut; and a conversation whole, `SPICES`, seven calls with their texts.
 */

import type { Call, CallColumns, Calls, Reading } from '@/lib/dashboard/reader';
import type { CallTexts } from '@/lib/dashboard/reader-texts';

type Event = Call['events'][number];
type Shown = CallTexts['sent'][number];
type User = Extract<Shown['block'], { kind: 'user' }>;
type Result = NonNullable<Extract<Shown['block'], { kind: 'tool_call' }>['result']>;

/** The time `second` seconds past the minute the conversation began in. */
export const at = (second: number): string => new Date(Date.UTC(2026, 10, 12, 8, 31, second)).toISOString().replace('.000', '');

// ------------------------------------------------------------------ the calls

/** A call of the conversation's, with no figure and nothing that happened in it. */
export const callOf = (over: Partial<Call> = {}): Call => ({
  key: 1,
  call: 1,
  conversation: 'c1',
  session: null,
  turn_seq: null,
  position: null,
  in_scope: true,
  focus: false,
  label: 'Call 1',
  first: '2026-11-12T08:31:01Z',
  last: null,
  detail: null,
  values: [],
  kinds: [],
  shown: [],
  events: [],
  ...over,
});

export const NO_DETAIL: Event['detail'] = { qualifier: null, tool: null, characters: null, denial: null, command: null, trigger: null, model: null };

/** An event of a call's, no error, of the kind `kind`, which reads `label`. */
export const event = (kind: string, label: string, more: Partial<Event> = {}): Event => ({ key: `${kind}:1`, kind, label, is_error: false, at: at(7), detail: NO_DETAIL, ...more });

/** The figures and the dimensions of the calls' answer, those the reader reads among others. */
export const COLUMNS: CallColumns = {
  zone: 'Europe/Amsterdam',
  figures: [
    { key: 'cost', label: 'Cost', format: 'usd', kinds: null },
    { key: 'tokens', label: 'Tokens', format: 'tokens', kinds: ['input', 'cache_write', 'cache_read', 'output'] },
    { key: 'ctx', label: 'Peak context', format: 'tokens', kinds: null },
    { key: 'waited', label: 'Waited', format: 'seconds', kinds: null },
    { key: 'took', label: 'Took', format: 'seconds', kinds: null },
    { key: 'miss_cost', label: 'Miss cost', format: 'usd', kinds: null },
  ],
  shows: [
    { key: 'model', label: 'Model', group: 'attribute' },
    { key: 'effort', label: 'Effort', group: 'attribute' },
    { key: 'miss_cause', label: 'Miss cause', group: 'attribute' },
  ],
};

interface Said {
  cost?: number;
  /** Its tokens: its input, the cache written, the cache read, its output. */
  tokens?: [number, number, number, number];
  waited?: number | null;
  took?: number | null;
  missCost?: number;
  missCause?: string;
  model?: string;
  effort?: string | null;
  events?: Event[];
}

/** The call `id` at `first`, with a figure under each of `COLUMNS`. */
export const call = (id: number, first: string, { cost = 0.5, tokens = [1_320, 20_600, 0, 280], waited = null, took = 12, missCost, missCause, model = 'claude-opus-4-5', effort = 'high', events = [] }: Said = {}): Call => {
  const [input, written, read, output] = tokens;
  return callOf({
    key: id,
    call: id,
    label: `Call ${id}`,
    first,
    values: [cost, input + written + read + output, input + written + read, waited, took, missCost ?? null],
    kinds: [null, tokens, null, null, null, null],
    shown: [
      { key: model, label: model },
      { key: effort, label: null },
      { key: missCause ?? null, label: missCause === undefined ? '(No cause)' : null },
    ],
    events,
  });
};

/** The calls' answer of a conversation; `total`, how many it has where that is more. */
export const conversation = (calls: Call[], total = calls.length): Calls => ({ ...COLUMNS, address: '', look: [], notes: [], conversation: 'c1', window: null, calls, total });

/** The conversation's reading, served whole. */
export const readingOf = (more: Partial<Reading> = {}): Reading => ({
  address: '',
  look: [],
  notes: [],
  conversation: 'c1',
  label: 'Sort the spices',
  started_by: null,
  status: 'served',
  why: null,
  stopped: false,
  whole: true,
  characters: 0,
  batch: null,
  batches: [],
  held: 0,
  total: 0,
  calls: [],
  ...more,
});

// ------------------------------------------------------------------ the texts

/** A block of a call's texts; `length`, that of one the server cut. */
export const shown = (block: Shown['block'], length: number | null = null): Shown => ({ block, length });

/** A call's texts, no block in any part of them but those given. */
export const texts = (over: Partial<CallTexts>): CallTexts => ({ call: 1, held: true, received: [], sent: [], after: [], ...over });

/** A message that came in `second` seconds in, `person` who sent it in one of Pilot's chats. */
export const user = (second: number, writer: User['writer'], text: string, person: User['person'] = null): Shown => shown({ kind: 'user', at: at(second), writer, person, text });

/** What a tool gave, `second` seconds in. */
export const result = (second: number, text: string, more: Partial<Result> = {}): Result => ({ at: at(second), error: false, images: [], text, ...more });

/** A call of the tool `name`, given `input`, with what it gave, none where its result has not come; `started`, the conversation of the sub-agent it started. */
export const tool = (name: string, input: Record<string, unknown>, held: Result | null = null, started: string | null = null): Shown =>
  shown({ kind: 'tool_call', at: at(1), tool: name, tool_use_id: `${name}:1`, input, result: held, started: null, conversation: started });

/** The most characters the server gives of a text it cuts. */
export const FIRST = 'x'.repeat(1_500);

/** A text of `count` lines. */
export const lines = (count: number) => Array.from({ length: count }, (_, line) => `line ${line + 1}`).join('\n');

/** A `Read` that was given `input`, with what it gave; none where its result has not come. */
export const readBlock = (input: Record<string, unknown>, given: string | null) => ({
  kind: 'tool_call' as const,
  at: '2026-11-12T08:31:04Z',
  tool: 'Read',
  tool_use_id: 'read:1',
  input,
  result: given === null ? null : { at: '2026-11-12T08:31:04Z', error: false, images: [], text: given },
  started: null,
  conversation: null,
});

// ------------------------------------------------------------------ a conversation whole

/** An agent's words, each paragraph of several lines in the drawer. */
const says = (second: number, ...paragraphs: string[]): Shown => shown({ kind: 'text', at: at(second), text: paragraphs.join('\n\n') });

const COUNTED = 'Cumin and sumac are in most of the recipes, coriander in every other one, and the rest in a few of them: the jars stand by that now, the common ones in front, where a cook at the stove reaches them.';
const LEFT = 'Four jars have no label. Two of them smell of nutmeg, so I put them by the baking shelf, and the other two wait for a cook who knows them: I would not guess at a jar that may be hot.';
const SHELVES = 'The shelves now go from the stove to the window. What a recipe asks for by the spoon stands at the front, what it asks for by the pinch behind it, and what no recipe has asked for this year on the top shelf.';

/** Work on a kitchen's spices, over an hour and six minutes of a Thursday morning: the context compacted before its fourth call, which misses the cache, and a wait past the cache's lifetime before its sixth, which misses it too. Each call's texts, by call. */
export const SPICES = {
  name: 'Sort the spices',
  calls: conversation([
    call(1, at(18), { cost: 0.22, took: 13 }),
    call(2, at(31), { cost: 0.05, took: 11, waited: 2, tokens: [10, 1_900, 20_600, 460] }),
    call(3, at(84), { cost: 0.04, took: 12, waited: 41, tokens: [12, 2_100, 22_500, 520] }),
    call(4, at(160), {
      cost: 0.25,
      took: 18,
      waited: 58,
      tokens: [2_900, 22_400, 0, 430],
      missCost: 0.25,
      missCause: 'compaction',
      events: [event('compaction', 'Compaction', { detail: { ...NO_DETAIL, trigger: 'auto' } }), event('cache_miss', 'Cache miss')],
    }),
    call(5, at(178), { cost: 0.02, took: 16, waited: 2, tokens: [9, 650, 22_400, 240] }),
    call(6, at(4_008), { cost: 0.24, waited: 3_817, took: 13, tokens: [1_150, 23_100, 0, 300], missCost: 0.24, missCause: 'ttl', events: [event('cache_miss', 'Cache miss'), event('past_ttl', "Wait past the cache's lifetime")] }),
    call(7, at(4_024), { cost: 0.03, took: 14, waited: 2, tokens: [8, 520, 23_100, 260] }),
  ]),
  texts: new Map(
    [
      texts({
        call: 1,
        received: [
          shown({ kind: 'attachment', at: at(4), type: 'instructions', text: 'Write a list as it stands on the shelf.\nAsk before a jar is thrown out.' }),
          shown({ kind: 'attachment', at: at(4), type: 'date', text: 'Today is 12 November.' }),
          user(5, 'brief', 'Sort the spices by how often the recipes use them, and label the jars that have none.'),
        ],
        sent: [says(17, 'I read the list of the spices first.'), tool('Read', { file_path: 'spices/list.md' }, result(19, 'cumin: 14 recipes\nsumac: 11\ncoriander: 9\nnutmeg: 4\nfennel: 2'))],
      }),
      texts({
        call: 2,
        sent: [
          says(30, 'The list has no count of the jars, so I have it looked for.'),
          tool('Agent', { description: 'Find where the jars are counted', subagent_type: 'Explore', prompt: 'Find the file that counts the jars, and say what stands in it.' }, result(71, 'The jars are counted in pantry/jars.md, a line a jar.'), 'jars'),
        ],
      }),
      texts({ call: 3, sent: [says(83, COUNTED), tool('Edit', { file_path: 'spices/list.md', old_string: 'fennel: 2', new_string: 'fennel: 2, no jar' }, result(85, 'The file was updated.'))] }),
      texts({
        call: 4,
        received: [shown({ kind: 'system', at: at(110), subtype: 'compact_boundary', text: 'Conversation compacted' }), user(111, 'notice', 'The list is sorted by the recipes’ counts, and the jars are counted in pantry/jars.md.')],
        sent: [says(159, COUNTED, SHELVES, LEFT)],
      }),
      texts({ call: 5, sent: [says(177, SHELVES, LEFT, COUNTED)] }),
      texts({ call: 6, received: [user(3_995, 'brief', 'Carry on: label the jars that are left.')], sent: [says(4_007, LEFT, COUNTED, SHELVES)] }),
      texts({ call: 7, sent: [says(4_023, 'The two jars of nutmeg have their label.'), tool('Edit', { file_path: 'pantry/jars.md', old_string: 'jar 12: ?', new_string: 'jar 12: nutmeg' }, result(4_025, 'The file was updated.'))] }),
    ].map((each) => [each.call, each]),
  ) as ReadonlyMap<number, CallTexts>,
};
