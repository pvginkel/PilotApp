/**
 * A call's texts whole (F154.7): the server cuts a long block at its first characters and answers it whole
 * apart, with every other of the conversation's or by itself, and the whole is put in place of the cut one
 * here. Pure, with no DOM.
 */

import type { components } from '@/lib/api/generated/types';
import type { CallTexts, Place } from './reader-texts';

type Shown = CallTexts['sent'][number];

/** A block whole, at its place. */
export type PlacedBlock = components['schemas']['ReadingTextsResponseSchema.ac264a0.PlacedBlockSchema'];

const PARTS = ['received', 'sent', 'after'] as const;

/** Whether the server cut a block of `call`. */
export const isCut = (call: CallTexts): boolean => PARTS.some((part) => call[part].some(({ length }) => length !== null));

/** Whether the server cut the block at `place` of `calls`; not where they hold no such block. */
export const cutAt = (calls: readonly CallTexts[], { call, part, index }: Place): boolean => (calls.find((each) => each.call === call)?.[part][index]?.length ?? null) !== null;

/** `blocks` by the call each stands on. */
export function byCall(blocks: readonly PlacedBlock[]): ReadonlyMap<number, PlacedBlock[]> {
  const held = new Map<number, PlacedBlock[]>();
  for (const block of blocks) {
    const those = held.get(block.call);
    if (those === undefined) held.set(block.call, [block]);
    else those.push(block);
  }
  return held;
}

/** `shown` with `block` in its place; as it stands where that was read before the tool's result had come. */
function put(shown: Shown, { block }: PlacedBlock): Shown {
  const early = block.kind === 'tool_call' && block.result === null && shown.block.kind === 'tool_call' && shown.block.result !== null;
  return early ? shown : { block, length: null };
}

/** The calls filled last, each with what it was filled with. */
const filled = new WeakMap<CallTexts, { blocks: readonly PlacedBlock[]; whole: CallTexts }>();

/** `call` with `blocks`, those of its own that came whole, in the place of its cut ones: the same object for the same blocks, so that the call is not drawn anew. */
export function whole(call: CallTexts, blocks: readonly PlacedBlock[] | undefined): CallTexts {
  if (blocks === undefined || !isCut(call)) return call;
  const before = filled.get(call);
  if (before?.blocks.length === blocks.length && before.blocks.every((block, index) => block === blocks[index])) return before.whole;
  const filledIn = { ...call };
  for (const part of PARTS) {
    const own = blocks.filter((block) => block.part === part);
    if (own.length > 0) filledIn[part] = call[part].map((shown, index) => {
      const block = shown.length === null ? undefined : own.find((each) => each.index === index);
      return block === undefined ? shown : put(shown, block);
    });
  }
  filled.set(call, { blocks, whole: filledIn });
  return filledIn;
}
