/**
 * The signed-in person, whom Core answers as on the record once their handle is chosen, and with the token's
 * name until then. Reading them records the sign-in.
 */

import { useGetPeopleSelf } from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

export type Self = components['schemas']['SelfResponseSchema.f477a1d'];

/** A person on the record, for whom Core answers all of these. */
export type KnownPerson = Self & {
  handle: string;
  name: string;
  alarms: boolean;
};

/** Whether the person is on the record, by the handle that they have chosen. */
export const isPerson = (self: Self): self is KnownPerson => self.handle !== null;

export function useSelf() {
  const query = useGetPeopleSelf();
  useUiStateInstrumentation('people.self', { isLoading: query.isLoading, error: query.error });
  return query;
}
