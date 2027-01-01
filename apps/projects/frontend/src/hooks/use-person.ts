/**
 * The signed-in person, whom Core has and the shell tells the page (pilot-core-frame), at each change of them too.
 * The page asks nobody for them.
 */

import { createContext, useContext, useSyncExternalStore } from 'react';
import type { Person as ToldPerson } from 'pilot-core-frame';
import { frame } from '@/lib/frame';

/** Them on the record: with their handle, their name, their avatar slot and where their alarms switch stands. */
type Person = ToldPerson & {
  handle: string;
  name: string;
  avatar_slot: number;
  alarms: boolean;
};

/** The person as the shell told them last. It opens an app for nobody before their handle is chosen, and whoever has one has all of it. */
export function useToldPerson(): Person {
  const { read, onChange } = frame().person;
  return useSyncExternalStore(onChange, read) as Person;
}

const PersonContext = createContext<Person | null>(null);

/** The page's frame provides the person to every screen in it. */
export const PersonProvider = PersonContext.Provider;

export function usePerson(): Person {
  const person = useContext(PersonContext);
  if (person === null) throw new Error("usePerson() is read only in the page's frame, which has the person of the shell");
  return person;
}
