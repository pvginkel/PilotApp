/**
 * The fleet's environments as the browser reads them from Pilot's server (GET
 * /api/projects/ui/environments, followed on `fleet_changed`, `use-fleet.ts`), and how they are shown:
 * each by its name, or its id where it has none, in KubeCoder's order, the desktop extension's (its
 * `vscode-desktop/lib/fleet.ts`), yours, those no client manages, apart from the managed ones
 * (F176.3, F176.5, F177.3).
 */

import type { components } from '@/lib/api/generated/types';

export type Fleet = components['schemas']['FleetSchema.ccd2dc9'];
export type FleetEnvironment = Fleet['environments'][number];
/** An environment as a line names it: its id, and its name where it has one. */
export type Named = Pick<FleetEnvironment, 'env_id' | 'name'>;

/** Whether it has a name; one that has none shows its id, in mono. */
export const named = (environment: Named): boolean => environment.name !== null && environment.name !== '';

/** The environment's label: its name, or its id where it has none. */
export const labelOf = (environment: Named): string => (named(environment) ? environment.name! : environment.env_id);

// A run of digits compares as the number it spells, so that PilotApp-2 comes before PilotApp-10.
const LABEL_ORDER = new Intl.Collator(undefined, { numeric: true });

/** KubeCoder's order: by the label, then by the id, which is unique. */
function compare(left: FleetEnvironment, right: FleetEnvironment): number {
  const byLabel = LABEL_ORDER.compare(labelOf(left), labelOf(right));
  if (byLabel !== 0) return byLabel;
  return left.env_id < right.env_id ? -1 : left.env_id > right.env_id ? 1 : 0;
}

/** The environments in KubeCoder's order. */
export const inOrder = (environments: readonly FleetEnvironment[]): FleetEnvironment[] => [...environments].sort(compare);

/** Yours and the managed ones, each in KubeCoder's order. */
export function splitFleet(environments: readonly FleetEnvironment[]): { mine: FleetEnvironment[]; managed: FleetEnvironment[] } {
  const sorted = inOrder(environments);
  return { mine: sorted.filter((environment) => environment.managed_by === null), managed: sorted.filter((environment) => environment.managed_by !== null) };
}

/** Whether the find text, trimmed and case-blind, lies in its name or its id; an empty one matches all. */
export function matches(environment: FleetEnvironment, text: string): boolean {
  const query = text.trim().toLowerCase();
  return query === '' || [environment.name, environment.env_id].some((word) => word !== null && word.toLowerCase().includes(query));
}

/**
 * A folder by the cwd rule, KubeCoder's display (F176.6): under /work/ without it, `/work/PilotApp`
 * as `PilotApp`; any other path, /work itself included, in full.
 */
export const cwdLabel = (path: string): string => (path.startsWith('/work/') && path.length > 6 ? path.slice(6) : path);

/** An environment and a folder as text, the tooltip of their one form (F176.14): "PilotApp-1 · PilotApp". */
export const whereText = (environment: Named, folder: string): string => `${labelOf(environment)} · ${cwdLabel(folder)}`;

/** The fleet with a change of `fleet_changed` written over it: the environments that came or changed, whole, and those that left. */
export function patchFleet(fleet: Fleet, changed: readonly FleetEnvironment[], left: readonly string[]): Fleet {
  const gone = new Set([...left, ...changed.map((environment) => environment.env_id)]);
  return { read: true, environments: [...fleet.environments.filter((environment) => !gone.has(environment.env_id)), ...changed] };
}
