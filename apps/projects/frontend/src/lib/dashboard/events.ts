/**
 * The kinds of event a chart draws (F164.2, F164.6; the mockup's `events.js`), a piece each chart that
 * has events uses: which are drawn, by what a person chose (`ev=`) and else by the chart's own default,
 * the errors alone under a series; and the sign of each, the mockup's glyph for a kind of Pilot's own
 * and a dot for any other, the labeller's among them. The kinds, their names and which of them are
 * errors are the answer's. Pure, with no DOM; `event-sign.tsx` draws a sign.
 */

import type { ViewState } from './state';

type Chosen = ViewState['events'];

/** A kind of event as Options offers it. */
export interface EventKind {
  key: string;
  label: string;
  /** Whether an event of it counts as an error. */
  isError: boolean;
  /** Its events in view. */
  count: number;
  drawn: boolean;
}

/** Whether events of `kind` are drawn: as was chosen, else `byDefault`, the chart's own. */
export const eventDrawn = (chosen: Chosen, kind: string, byDefault: boolean): boolean => chosen?.find((each) => each.kind === kind)?.drawn ?? byDefault;

/** What is chosen once `kind` is turned over: the kinds that depart from the chart's default, `byDefault` this one's; none where none does. */
export function eventTurned(chosen: Chosen, kind: string, byDefault: boolean): Chosen {
  const drawn = !eventDrawn(chosen, kind, byDefault);
  const others = (chosen ?? []).filter((each) => each.kind !== kind);
  const next = drawn === byDefault ? others : [...others, { kind, drawn }];
  return next.length === 0 ? null : next;
}

/** What a kind's sign is: a glyph, or a dot, in a ringed disc; a cross for a cache miss; the hatch of a wait past the cache's lifetime. */
type Sign = { shape: 'disc'; glyph: string; dot: boolean } | { shape: 'cross' } | { shape: 'hatch' };

/** A disc's radius; its glyph is drawn about its middle, inside 3.2 but for an arrow's tip. */
export const SIGN_RADIUS = 6;

const disc = (glyph: string): Sign => ({ shape: 'disc', glyph, dot: false });

const SIGNS: ReadonlyMap<string, Sign> = new Map([
  ['api_retry', disc('M2.6,-1.2 A2.9,2.9 0 1 1 0.6,-2.85 M-0.9,-4.1 L0.7,-2.85 L-0.9,-1.5')],
  ['api_error', disc('M0,-3.2 L0,0.8 M0,2.9 L0,2.9')],
  ['hook_error', disc('M-1.4,-3.2 L-1.4,0.9 A1.8,1.8 0 0 0 2.2,0.9 L2.2,-0.4')],
  ['model_fallback', disc('M0,-3.2 L0,3 M-2.4,0.7 L0,3.1 L2.4,0.7')],
  ['max_tokens', disc('M-3,-3.1 L3,-3.1 M0,3.2 L0,-1.2 M-2.2,0.9 L0,-1.3 L2.2,0.9')],
  ['refusal', disc('M-2,2 L2,-2 M3,0 A3,3 0 1 1 -3,0 A3,3 0 1 1 3,0')],
  ['output_saved', disc('M0,-3.2 L0,1 M-2.1,-1.1 L0,1.1 L2.1,-1.1 M-3,3 L3,3')],
  ['interrupt', disc('M-1.4,-2.8 L-1.4,2.8 M1.4,-2.8 L1.4,2.8')],
  ['denied', disc('M-2.8,0 L2.8,0')],
  ['compaction', disc('M-3.1,-2.3 L3.1,-2.3 M-1.9,0 L1.9,0 M-0.7,2.3 L0.7,2.3')],
  ['rewind', disc('M0.4,-2.8 L-2.4,0 L0.4,2.8 M3.2,-2.8 L0.4,0 L3.2,2.8')],
  ['cache_miss', { shape: 'cross' }],
  ['past_ttl', { shape: 'hatch' }],
]);

const DOT: Sign = { shape: 'disc', glyph: 'M0,0 L0,0', dot: true };

/** The sign of `kind`: the dot for one that has none of its own. */
export const signOf = (kind: string): Sign => SIGNS.get(kind) ?? DOT;

/** The colour an event is told in: an error's and a cache miss's the danger colour; muted for a tool's output saved to disk, which is no trouble; the warning's for any other. */
export const toneOf = (kind: string, isError: boolean): 'danger' | 'quiet' | 'warning' => (isError || signOf(kind).shape === 'cross' ? 'danger' : kind === 'output_saved' ? 'quiet' : 'warning');
