/**
 * The signed-in person, whom Core has: GET /api/core/ui/people/self answers them as on the record
 * once their handle is chosen, and with the token's name until then. Reading it records the sign-in.
 * Their switch *Join projects started on my behalf* is this app's own (`use-profile-switches.ts`).
 *
 * A write of theirs at Core has the page read every query again, as one at its own backend has.
 */

import { createContext, useContext } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { answerOf, core } from '@/lib/api/core';
import type { components } from '@/lib/api/generated/core-types';
import { READ_AFTER_A_WRITE } from '@/lib/api/generated/hooks';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

export type Self = components['schemas']['SelfResponseSchema.f477a1d'];

/**
 * The signed-in person once their handle is chosen: on the record, with their avatar slot and where
 * their alarms switch stands.
 */
type Person = Self & {
  handle: string;
  name: string;
  avatar_slot: number;
  alarms: boolean;
};

/** The API answers a person with a handle with all of these, as the record holds them. */
export function isPerson(self: Self): self is Person {
  return self.handle !== null;
}

export function useSelf() {
  const query = useQuery({ queryKey: ['getPeopleSelf'], queryFn: () => answerOf(core.GET('/api/core/ui/people/self')) });
  useUiStateInstrumentation('people.self', { isLoading: query.isLoading, error: query.error });
  return query;
}

/** Writes the person's handle, which puts them on the record. */
export function useChooseHandle() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (handle: string) => answerOf(core.POST('/api/core/ui/people/self/handle', { body: { handle } })),
    onSuccess: () => void queryClient.invalidateQueries(READ_AFTER_A_WRITE),
  });
}

/** Turns the person's alarms switch (F142.1), the turn pending until they are read again. */
export function useTurnAlarms() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (alarms: boolean) => answerOf(core.PUT('/api/core/ui/people/self/alarms', { body: { alarms } })),
    onSuccess: () => queryClient.invalidateQueries(READ_AFTER_A_WRITE),
  });
}

const PersonContext = createContext<Person | null>(null);

/** The shell provides the person to every screen under it, and opens none before the handle. */
export const PersonProvider = PersonContext.Provider;

export function usePerson(): Person {
  const person = useContext(PersonContext);
  if (person === null) throw new Error('usePerson() is read only under the shell, once the handle is chosen');
  return person;
}
