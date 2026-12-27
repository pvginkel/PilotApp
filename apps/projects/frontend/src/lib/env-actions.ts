/**
 * What a row of the Environments popup offers, KubeCoder's (its `vscode-desktop/lib/env-actions.ts`):
 * the verbs of the row's buttons by state (`LIFECYCLE_SLOT`, F177.6), those of its menu
 * (`CONTEXT_MENU`, F177.7), each verb's word, and the text each verb that asks first confirms with
 * (`CONFIRMATIONS`, F177.8), verbatim; and Rename's prompt (its `extension.ts`, F177.11).
 */

import type { FleetEnvironment } from '@/lib/fleet';

type Status = FleetEnvironment['status'];
export type LifecycleVerb = 'start' | 'stop' | 'retry' | 'kill';
export type ContextMenuVerb = 'restart' | 'reset' | 'delete' | 'rename';
export type RowVerb = LifecycleVerb | ContextMenuVerb;
type ConfirmedVerb = 'kill' | 'restart' | 'reset' | 'delete';

export const LIFECYCLE_SLOT: Record<Status, readonly LifecycleVerb[]> = {
  running: ['stop'],
  stopped: ['start'],
  error: ['retry', 'kill'],
  provisioning: ['kill'],
  starting: ['kill'],
  stopping: ['kill'],
  deleting: [],
};

export const CONTEXT_MENU: Record<Status, readonly ContextMenuVerb[]> = {
  running: ['restart', 'delete', 'rename'],
  stopped: ['reset', 'delete', 'rename'],
  error: ['delete', 'rename'],
  provisioning: ['delete', 'rename'],
  starting: ['delete', 'rename'],
  stopping: ['rename'],
  deleting: ['delete'],
};

export const VERB_WORDS: Record<RowVerb, string> = {
  start: 'Start',
  stop: 'Stop',
  retry: 'Retry',
  kill: 'Kill',
  restart: 'Restart',
  reset: 'Reset',
  delete: 'Delete',
  rename: 'Rename',
};

export const CONFIRMATIONS: Record<ConfirmedVerb, string> = {
  kill: "The pod is force-removed at zero grace to recover a stuck environment. The environment's storage, its address and its DNS name are kept, and it can be started again.",
  restart:
    'The pod is recreated against the on-disk configuration, so running sessions and tool-container state go with it. A configuration the controller refuses is reported without touching the running environment.',
  reset:
    "This wipes the environment's storage — /work, the persistent home folders and the services' data — then rebuilds it from the repository's manifest and brings it back up. The environment keeps its id, its address and its DNS name.",
  delete: "This removes the pod, the environment's storage, its load-balancer address and its .home DNS name. The shared home folder is kept.",
};

export const RENAME_PROMPT = 'The name this environment is shown under. Leave it empty to clear the name and fall back to the env-id.';

/** The state offers the verb, on the row's buttons or in its menu. */
export function offers(status: Status, verb: RowVerb): boolean {
  return (LIFECYCLE_SLOT[status] as readonly RowVerb[]).includes(verb) || (CONTEXT_MENU[status] as readonly RowVerb[]).includes(verb);
}
