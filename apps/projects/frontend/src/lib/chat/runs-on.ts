/**
 * The model and effort a chat runs on, as the composer's foot names them (F44.2): "Opus · Extra".
 * A model is named by its family (F139.2), Sonnet, Opus or Fable, and an effort by the name
 * claude.ai gives it, `xhigh` "Extra" (F44.3). The brain's model and effort are deployment
 * configuration, free text `claude` takes, a model's full name among them: one with no name here
 * shows as it is set. A new chat picks its own before its first Send (F178.6), each the server's
 * default until picked.
 */

import type { components } from '@/lib/api/generated/types';

export type ModelFamily = components['schemas']['StandaloneChatOfferSchema.10cbd67.ModelFamily'];
export type ReasoningEffort = components['schemas']['StandaloneChatOfferSchema.10cbd67.ReasoningEffort'];

/** What a chat runs on, as the server says it. */
export type RunsOn = components['schemas']['ChatRunsOnSchema.f9d9b43'];

/** What a new chat offers to pick, as the server says it: the two lists and the default of each. */
export type Offer = components['schemas']['StandaloneChatOfferSchema.10cbd67'];

/** A new chat's pick of its model and effort: each null for the server's default. */
export interface RunsOnPick {
  model: ModelFamily | null;
  reasoning_effort: ReasoningEffort | null;
}

/** Nothing picked: the server's defaults. */
export const DEFAULTS: RunsOnPick = { model: null, reasoning_effort: null };

export const MODELS: Readonly<Record<ModelFamily, string>> = { sonnet: 'Sonnet', opus: 'Opus', fable: 'Fable' };
export const EFFORTS: Readonly<Record<ReasoningEffort, string>> = { low: 'Low', medium: 'Medium', high: 'High', xhigh: 'Extra', max: 'Max' };

const nameIn = (names: Readonly<Record<string, string>>, value: string): string => (Object.hasOwn(names, value) ? names[value] : value);

/** The model and effort as the composer's foot shows them: "Opus · Extra". */
export const runsOnName = ({ model, reasoning_effort }: RunsOn): string => `${nameIn(MODELS, model)} · ${nameIn(EFFORTS, reasoning_effort)}`;

/** What a new chat runs on: the pick, the server's default where it has none; undefined until the offer is read. */
export const runsOnOf = (offer: Offer | undefined, picked: RunsOnPick): RunsOn | undefined =>
  offer === undefined
    ? undefined
    : { model: picked.model ?? offer.default_model, reasoning_effort: picked.reasoning_effort ?? offer.default_reasoning_effort };
