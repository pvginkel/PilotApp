/**
 * What Pilot works on, invented: the document of a cut-over whose action A1 Pilot claimed, the work
 * item that does it, what Pilot does on the document meanwhile, and the action as that work holds
 * it and as it hands it back.
 */

import type { Block, BodyPart, PilotsWork } from '@/hooks/use-timeline';
import { section } from '@/testing/document';
import { block, option, PILOT } from '@/testing/timeline';

export const ROTATING = { id: '00000000-0000-4000-8000-0000000000b1', title: 'Rotating the CI token' };
export const CUT_OVER = { id: '00000000-0000-4000-8000-0000000000b2', title: 'The cut-over' };
/** The heading of A1's own section, and the note on Pilot's claim of it. */
export const TOKEN = 'The CI token';
export const CLAIM_NOTE = 'Pilot rotates it under the standing grant.';

/** What Pilot does while that work item is queued or runs, on the action it holds, and on the document once nothing else of it is open. */
export const DOING = { doing: 'doing', work: ROTATING, pulse: true, asked_in: null } satisfies PilotsWork;

/** A1 as Pilot claimed it, held by nothing. */
export const claimed = (over: Partial<Block> = {}): Block =>
  block({
    id: 'A1',
    kind: 'action',
    answer: 'Pilot does it',
    by: PILOT,
    at: '2026-10-20T09:00:00Z',
    note: CLAIM_NOTE,
    claim: { work: ROTATING, undone: false },
    ...over,
  });
export const HELD = claimed({ held: DOING });
export const UNDONE = claimed({ claim: { work: ROTATING, undone: true } });

/** The document's other ask. */
export const DAY = block({ options: [option('Friday'), option('Monday')] });

/** The document's text, A1 held and the day open unless given so. */
export const cutOver = ({ token = HELD, day = DAY } = {}): BodyPart[] => [...section(TOKEN, token), ...section('The day', day)];
