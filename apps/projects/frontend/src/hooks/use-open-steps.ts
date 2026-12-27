/**
 * The plan's steps whose notes show (F3.6): several at once, the plan's popover and the phone's Plan
 * tab showing the same ones, each until it is pressed again. They are kept in the page while the
 * popover is closed or another tab shows, until another project opens.
 */

import { useCallback, useSyncExternalStore } from 'react';

/** The project opened last, and its steps standing open, by their ids. */
let opened: { project: string | null; steps: ReadonlySet<string> } = { project: null, steps: new Set() };
const NONE: ReadonlySet<string> = new Set();
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

const stepsOf = (projectId: string): ReadonlySet<string> => (opened.project === projectId ? opened.steps : NONE);

function keep(projectId: string, steps: ReadonlySet<string>): void {
  opened = { project: projectId, steps };
  listeners.forEach((listener) => listener());
}

/** The project opens: another's steps are dropped, its own stay as they were left. */
export function enterPlan(projectId: string): void {
  if (opened.project !== projectId) keep(projectId, NONE);
}

export interface OpenSteps {
  steps: ReadonlySet<string>;
  /** Shows the step's notes, where they do not show. */
  show: (step: string) => void;
  /** A press on the step: its notes shown, or hidden again. */
  toggle: (step: string) => void;
}

/** The project's steps standing open. */
export function useOpenSteps(projectId: string): OpenSteps {
  const steps = useSyncExternalStore(subscribe, () => stepsOf(projectId));
  const show = useCallback((step: string) => keep(projectId, new Set([...stepsOf(projectId), step])), [projectId]);
  const toggle = useCallback(
    (step: string) => {
      const others = [...stepsOf(projectId)].filter((other) => other !== step);
      keep(projectId, new Set(stepsOf(projectId).has(step) ? others : [...others, step]));
    },
    [projectId],
  );
  return { steps, show, toggle };
}
