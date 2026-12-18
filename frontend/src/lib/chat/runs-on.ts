/**
 * The model and effort a chat runs on, as the composer's foot names them (F44.2): "Opus · Extra".
 * A model is named by its family (F139.2), Sonnet, Opus or Fable, and an effort by the name
 * claude.ai gives it, `xhigh` "Extra" (F44.3). The brain's model and effort are deployment
 * configuration, free text `claude` takes, a model's full name among them: one with no name here
 * shows as it is set.
 */

import type { components } from '@/lib/api/generated/types';

type ModelFamily = components['schemas']['StandaloneChatOfferSchema.10cbd67.ModelFamily'];
type ReasoningEffort = components['schemas']['StandaloneChatOfferSchema.10cbd67.ReasoningEffort'];

/** What a chat runs on, as the server says it. */
export type RunsOn = components['schemas']['ChatRunsOnSchema.f9d9b43'];

const MODELS: Readonly<Record<ModelFamily, string>> = { sonnet: 'Sonnet', opus: 'Opus', fable: 'Fable' };
const EFFORTS: Readonly<Record<ReasoningEffort, string>> = { low: 'Low', medium: 'Medium', high: 'High', xhigh: 'Extra', max: 'Max' };

const nameIn = (names: Readonly<Record<string, string>>, value: string): string => (Object.hasOwn(names, value) ? names[value] : value);

/** The model and effort as the composer's foot shows them: "Opus · Extra". */
export const runsOnName = ({ model, reasoning_effort }: RunsOn): string => `${nameIn(MODELS, model)} · ${nameIn(EFFORTS, reasoning_effort)}`;
