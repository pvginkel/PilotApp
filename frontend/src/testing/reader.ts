/**
 * A conversation in the reader, invented: a call as the calls' answer has it, and a call's texts as the
 * reading serves them, a block at a time, with the length of one the server cut.
 */

import type { Call } from '@/lib/dashboard/reader';
import type { CallTexts } from '@/lib/dashboard/reader-texts';

type Shown = CallTexts['sent'][number];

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

/** A block of a call's texts; `length`, that of one the server cut. */
export const shown = (block: Shown['block'], length: number | null = null): Shown => ({ block, length });

/** A call's texts, no block in any part of them but those given. */
export const texts = (over: Partial<CallTexts>): CallTexts => ({ call: 1, held: true, received: [], sent: [], after: [], ...over });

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
