/** The week's usage as Agents tells of it: what a read of it answers, and the same body with each event of its move. */

/** An overrule of the week's halt: the allowance, on to a share of the quota, or run-out, on to the wall. */
export type OverruleKind = 'allowance' | 'run_out';

export interface UsageLimit {
  /** `week`, over all models; `week_model`, the week's of one model; `five_hour`, the five-hour window's; `other`, one that Pilot has no words for. */
  kind: 'week' | 'week_model' | 'five_hour' | 'other';
  /** The usage endpoint's own name for an `other` one, null where it gives none; null for the rest. */
  name: string | null;
  /** The model it is the limit of, null where it is no one model's. */
  model: string | null;
  /** Its used share, a fraction. */
  share: number;
  /** When it resets, null where the endpoint doesn't say. */
  resets_at: string | null;
}

/** What may be made ahead of the week's next halt, a pre-approval. */
export interface Ahead {
  /** The halt it is for, by the week's share that it would come at. */
  ahead_of: number;
  /** The allowance, where the halt has one, with the share that work would go on to, then run-out, which has none. */
  offers: { kind: OverruleKind; target: number | null }[];
  /** The one made ahead that waits, null while none does. */
  given: { id: number; kind: OverruleKind } | null;
}

export interface Usage {
  /** The week's used share of the quota, a fraction; null while there is none to show. */
  share: number | null;
  /** The share that the work next stops at, null for nowhere. */
  stops_at: number | null;
  /** When the figures were taken, while they are stale; null while they are fresh. */
  as_of: string | null;
  /** The plan's limits, in the usage endpoint's order. */
  limits: UsageLimit[];
  /** The week's usage by product, each its share of it. */
  products: { name: string; share: number }[];
  /** What may be made ahead of the week's next halt, null while nothing may. */
  ahead: Ahead | null;
}
