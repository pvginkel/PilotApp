/**
 * Going to a place in the plan (F185.6): a plan task's link lands in the plan's popover at its
 * step, the Plan tab on a phone; a plan note's under its step there, its step's notes shown, or,
 * the plan's own, in the head's notes; each scrolled into view and flashed (F185.7). A link to a
 * removed task or a struck note opens the plan alone. The place is kept in the page, by the
 * project, until the plan reaches it; each go puts it afresh, so the same place is gone to again.
 */

import { useCallback, useEffect, useSyncExternalStore } from 'react';
import { useReached } from '@/hooks/use-reached';

/** Where in the plan a landing goes. */
export interface PlanPlace {
  /** The step whose row, or whose note, is gone to; none for the plan's own note, or the plan alone. */
  step: string | null;
  /** The note gone to; none for a step's row, or the plan alone. */
  note: string | null;
}

/** Whether the place is the plan's own note, which the head's notes show, not the plan. */
export const isOwnNote = (place: PlanPlace): boolean => place.step === null && place.note !== null;

/** The key a note flashes under among a plan's steps, which flash under their ids. */
export const noteKey = (noteId: string): string => `notes/${noteId}`;

let places: Record<string, PlanPlace | undefined> = {};
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function update(projectId: string, place: PlanPlace | undefined): void {
  places = { ...places, [projectId]: place };
  listeners.forEach((listener) => listener());
}

/** Puts the place the project's plan goes to. */
export function goToPlan(projectId: string, place: PlanPlace): void {
  update(projectId, { ...place });
}

/** The place the project's plan goes to, none once reached, and its reach. */
export function usePlanPlace(projectId: string) {
  const place = useSyncExternalStore(subscribe, () => places[projectId] ?? null);
  /** `which` was gone to: dropped where it is still the place. */
  const reached = useCallback(
    (which: PlanPlace) => {
      if (places[projectId] === which) update(projectId, undefined);
    },
    [projectId],
  );
  return { place, reached };
}

/** A landing in the plan: its place, its key, the same while the address names the same place, and its entry's press. */
export interface PlanLanding {
  place: PlanPlace;
  key: string;
  press: number | undefined;
}

/**
 * The place in the plan an address lands on, gone to with `toPlan` once, again once the address has
 * named another and come back, and again at a later press (`use-reached.ts`).
 */
export function usePlanLanding(landing: PlanLanding | null, toPlan: (place: PlanPlace) => void): void {
  const gone = useReached();
  useEffect(() => {
    const key = landing?.key ?? null;
    if (gone.has(key, landing?.press)) return;
    gone.set(key, landing?.press);
    if (landing !== null) toPlan(landing.place);
  });
}
