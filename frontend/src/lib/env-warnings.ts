/**
 * Pilot's warnings on an act of the Environments popup (F177.9, F177.13), said in its question
 * before KubeCoder's text, from what Pilot's record holds as the question opens: on an environment
 * where a work item's turn is running, starting or held to resume, a line per work item on each
 * act that stops or replaces the pod, Stop's adding that it breaks the run; on one a work item is
 * bound to between its turns, a line per work item on Reset and Delete alone; on the store, the
 * store's line on each of the five. Stop asks first only under a warning.
 */

import type { EnvironmentWarningsSchema_ccd2dc9 } from '@/lib/api/generated/hooks';

/** The acts a warning of Pilot's goes with: those that stop or replace the environment's pod. */
type WarnedVerb = 'stop' | 'kill' | 'restart' | 'reset' | 'delete';

const STORE_LINE = "This is the environment Pilot's brain runs in. While it is down, Pilot answers no chat and runs no work.";

/** The warnings' lines on `verb` on the environment shown as `name`, in the question's order; none where no warning goes with it. */
export function warningLines(verb: WarnedVerb, name: string, { running, waiting, store }: EnvironmentWarningsSchema_ccd2dc9): string[] {
  const lines = running.map((title) => `${name} is running the work item “${title}”.`);
  if (verb === 'stop' && running.length > 0) lines.push('Stopping it breaks that run.');
  if (verb === 'reset' || verb === 'delete') lines.push(...waiting.map((title) => `${name} holds the work item “${title}”; its next turn resumes there.`));
  if (store) lines.push(STORE_LINE);
  return lines;
}
