/** The harbour's weather, as its backend sends it to Core: conditions for the gold bar, which no code of the shell's names. */

import type { components } from '@/lib/api/generated/types';

export type Weather = Omit<components['schemas']['ShownConditionsSchema.0b1facc.ShownConditionSchema'], 'id'>;

/** Fog since 20 October 2026, each spec's own fields over it. */
export const fog = (over: Partial<Weather> = {}): Weather => ({
  key: 'fog',
  weight: 20,
  icon: 'hourglass',
  words: 'Fog in the harbour',
  title: 'The harbour has been in fog',
  detail: ['The mole was seen last at ', { at: '2026-10-20T09:20:00Z' }, '. No ship sails.'],
  since: '2026-10-20T10:00:00Z',
  button: null,
  ...over,
});

/** A button that sends the pilots out to so many ships, which the harbour refuses where there is none (tiny_site.py). */
export const pilotsFor = (ships: number): Weather['button'] => ({
  words: 'Send the pilots out',
  does: 'Every ship gets a pilot.',
  address: `/api/harbour/ui/pilots/${ships}`,
});
