/**
 * The usage endpoint's answer as KubeCoder's reading carries it, invented: its models, products,
 * shares and times are no real account's (F135.10). A spec gives the fake controller one with a
 * reading (`Controller.usage()`).
 */

/** A window's share of the subscription's quota, a fraction; a window given none is left out of the reading. */
export interface Shares {
  five_hour?: number;
  seven_day?: number;
}

/** One of the plan's limits, as the endpoint lists it; `percent` its share, in per cent. */
interface AnswerLimit {
  kind?: string;
  percent?: number;
  resets_at?: string | null;
  scope?: { model?: { display_name: string } | null } | null;
}

/** What one product used of the week, as the endpoint lists it. */
interface AnswerProduct {
  display_name: string;
  percent: number;
}

export interface UsageAnswer {
  limits: AnswerLimit[];
  seven_day_breakdown: { rows: AnswerProduct[] };
}

// eslint-disable-next-line no-restricted-properties -- A reset's times are real ones, counted from now.
export const fromNow = (ms: number): Date => new Date(Date.now() + ms);

const HOUR = 60 * 60_000;

const PRODUCTS: AnswerProduct[] = [
  { display_name: 'Workbench', percent: 70 },
  { display_name: 'Sketchpad', percent: 30 },
];

/** An answer whose five-hour window and week stand at `shares`, a window given none not listed, or with `limits` for its own, and the week by product. */
export function usageAnswer(shares: Shares, { limits = limitsOf(shares), products = PRODUCTS }: { limits?: AnswerLimit[]; products?: AnswerProduct[] } = {}): UsageAnswer {
  return { limits, seven_day_breakdown: { rows: products } };
}

function limitsOf({ five_hour, seven_day }: Shares): AnswerLimit[] {
  return [
    ...(five_hour === undefined ? [] : [{ kind: 'session', percent: percentOf(five_hour), resets_at: fromNow(5 * HOUR).toISOString(), scope: null }]),
    ...(seven_day === undefined ? [] : [{ kind: 'weekly_all', percent: percentOf(seven_day), resets_at: fromNow(72 * HOUR).toISOString(), scope: null }]),
  ];
}

/** A share in per cent, to the hundredth: no float's rest. */
const percentOf = (share: number) => Math.round(share * 10_000) / 100;
