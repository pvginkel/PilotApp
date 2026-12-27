/**
 * The Environments popup's two lists (F177.3), KubeCoder's, its desktop extension's (its
 * `vscode-desktop/lib/env-list.ts`): one at a time, the default list every environment but the
 * cleanly stopped and the cleanly managed, the ones that need nothing of a person, and the hidden
 * list exactly those, both in KubeCoder's order; and the dimmed description the popup's head draws
 * after its title.
 */

import { inOrder, type FleetEnvironment } from '@/lib/fleet';

/** In normal mode and carrying no issue, warning or error alike. */
const untroubled = (environment: FleetEnvironment): boolean => environment.mode === 'normal' && environment.issues.length === 0;

/** Stopped, in normal mode, with no issue. */
const cleanlyStopped = (environment: FleetEnvironment): boolean => environment.status === 'stopped' && untroubled(environment);

/** Managed by any client, in any state but error, in normal mode, with no issue. */
const cleanlyManaged = (environment: FleetEnvironment): boolean =>
  environment.managed_by !== null && environment.status !== 'error' && untroubled(environment);

interface EnvironmentList {
  /** The rows the popup shows, in KubeCoder's order. */
  rows: FleetEnvironment[];
  /** The head's description, or null for none. */
  description: string | null;
  /** Whether the hidden list holds any. */
  anyHidden: boolean;
}

/**
 * The list the popup shows, the hidden one where `hiddenShown`. The hidden list's description reads
 * "hidden"; the default list's counts what it hides by kind, "26 stopped · 19 managed", a stopped
 * managed environment counted once, as managed, a kind with none left out, and is null where
 * nothing is hidden.
 */
export function environmentList(environments: readonly FleetEnvironment[], hiddenShown: boolean): EnvironmentList {
  const shown: FleetEnvironment[] = [];
  const hidden: FleetEnvironment[] = [];
  let stopped = 0;
  let managed = 0;
  for (const environment of inOrder(environments)) {
    if (!(cleanlyStopped(environment) || cleanlyManaged(environment))) {
      shown.push(environment);
      continue;
    }
    hidden.push(environment);
    if (environment.managed_by === null) stopped += 1;
    else managed += 1;
  }
  const anyHidden = hidden.length > 0;
  if (hiddenShown) return { rows: hidden, description: 'hidden', anyHidden };
  const counts = [...(stopped > 0 ? [`${stopped} stopped`] : []), ...(managed > 0 ? [`${managed} managed`] : [])];
  return { rows: shown, description: counts.length > 0 ? counts.join(' · ') : null, anyHidden };
}
