/**
 * What the Environments popup's acts share, its row's buttons, its menu's verbs and Rename's field
 * alike (F177.6, F177.7, F177.12): the popup holds what they read and write (`useEnvActs`) and hands
 * it to its rows, where a row's buttons and its menu each keep their own press (`useEnvWrite`), and
 * each toasts what stopped its own. A press reads the fleet as the browser holds it first
 * (`offeredIn()`): on an environment it no longer holds it toasts "<name> is no longer in the
 * fleet.", on a verb its state no longer offers "<name> is <state> now — <Verb> is no longer offered
 * on it.", and sends nothing. An act that writes is the app's one press (F148), and a refusal is a
 * toast in KubeCoder's words, "Could not <verb> <name> — <cause>", the cause the controller's
 * "<title> — <detail>". Its form event is `envs.<verb>`'s: `success` where the controller took the
 * act, `error` otherwise. An act that asks first, and Stop, which asks under a warning of Pilot's
 * alone, reads Pilot's warnings on it from the record as its question opens (F177.9),
 * GET /api/projects/ui/environments/<env_id>/warnings, as the app's one press: its question says
 * them before KubeCoder's text, and Stop under none writes in the same press, asking nothing, once
 * the fleet read again as the warnings land still offers it. Rename (F177.11) reads no warnings and
 * is no
 * press: its field has gone by the time it writes, POST
 * /api/projects/ui/environments/<env_id>/rename with the name as typed, so it waits on no other
 * press.
 */

import { useFleetNow } from '@/hooks/use-fleet';
import { usePress } from '@/hooks/use-press';
import { useToast } from '@/hooks/use-toast';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import {
  useDeleteEnvironmentsByEnvId,
  usePostEnvironmentsKillByEnvId,
  usePostEnvironmentsRenameByEnvId,
  usePostEnvironmentsResetByEnvId,
  usePostEnvironmentsRestartByEnvId,
  usePostEnvironmentsStopByEnvId,
  type EnvironmentActSchema_ccd2dc9,
} from '@/lib/api/generated/hooks';
import { CONFIRMATIONS, offers, VERB_WORDS, type RowVerb } from '@/lib/env-actions';
import { warningLines } from '@/lib/env-warnings';
import { labelOf, type Fleet, type FleetEnvironment } from '@/lib/fleet';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';
import { parseApiError } from '@/lib/utils/error-parsing';

/** The acts that write and answer done or the controller's refusal, each of which a warning of Pilot's goes with. */
type WriteVerb = 'stop' | 'kill' | 'restart' | 'reset' | 'delete';

/** The key of a press that reads the warnings on an act, before the verb. */
const READ = 'read:';

/** The controller's refusal, in its words: its title and its detail. */
export interface Refusal {
  reason: string | null;
  detail: string | null;
}

/**
 * The cause of a refusal, a failed read or a failed start: the controller's title and detail,
 * "<title> — <detail>", the title alone where there is no detail. A refusal and a read give the title
 * as their `reason`; a start gives it as its `title`, null where no refusal failed it, and then its
 * `reason` is the cause. "Failed" where nothing is given.
 */
export const causeOf = ({ reason, detail, title = reason }: Refusal & { title?: string | null }): string =>
  title === null ? (reason ?? 'Failed') : detail === null ? title : `${title} — ${detail}`;

/** What a press on an environment reads and writes. */
export interface EnvActs {
  /** The fleet as the browser holds it when called, which may be ahead of the rows drawn. */
  fleetNow: () => Fleet | undefined;
  /** Pilot's warnings on the act, read from the record, each a line of its question; refused where the read fails. */
  warnings: (verb: WriteVerb, now: FleetEnvironment) => Promise<string[]>;
  /** Writes the act on the environment: the controller's refusal, or null where it took it; rejects where the request fails, toasted by then. */
  send: (verb: WriteVerb, now: FleetEnvironment) => Promise<Refusal | null>;
  /** Renames the environment to the name as typed, answered as `send` is. */
  rename: (now: FleetEnvironment, name: string) => Promise<Refusal | null>;
}

/** The environment as the fleet holds it, where it still offers `verb`; else the words that say why not. */
export function offeredIn(fleet: Fleet | undefined, environment: FleetEnvironment, verb: RowVerb): FleetEnvironment | string {
  const now = fleet?.environments.find((candidate) => candidate.env_id === environment.env_id);
  if (now === undefined) return `${labelOf(environment)} is no longer in the fleet.`;
  if (!offers(now.status, verb)) return `${labelOf(now)} is ${now.status} now — ${VERB_WORDS[verb]} is no longer offered on it.`;
  return now;
}

/** The environment as the fleet holds it now, where it still offers `verb`; else null, and a toast that says why. */
export type EnvCheck = (environment: FleetEnvironment, verb: RowVerb) => FleetEnvironment | null;

export function useEnvCheck({ fleetNow }: EnvActs): EnvCheck {
  const { showError } = useToast();
  return (environment, verb) => {
    const now = offeredIn(fleetNow(), environment, verb);
    if (typeof now !== 'string') return now;
    showError(now);
    return null;
  };
}

export interface EnvWrite {
  /** The act on the environment as the fleet holds it now: whether the controller took it; null where another press waits. */
  write: (verb: WriteVerb, now: FleetEnvironment) => Promise<boolean> | null;
  /**
   * The press of an act that asks first, on the environment as the fleet holds it now: reads
   * Pilot's warnings on it, then calls `open` with its question's lines, the warnings' before
   * KubeCoder's text. Stop under no warning asks nothing: the fleet is read again as the warnings
   * land, as the question's act reads it, and it is written in the same press. A failed read is
   * a toast, and opens nothing; while another press waits, it does nothing.
   */
  ask: (verb: WriteVerb, now: FleetEnvironment, open: (lines: string[]) => void) => void;
  /** The verb whose write of this hook's waits; null while none does. */
  held: string | null;
  /** The verb whose warnings this hook's press reads, Stop's write under none included; null while none does. */
  reading: string | null;
}

/** Sends the act and says how it went: its form event, and a refusal's toast; whether the controller took it. */
function useReport(): (verb: WriteVerb | 'rename', now: FleetEnvironment, send: () => Promise<Refusal | null>) => Promise<boolean> {
  const { showError } = useToast();
  return (verb, now, send) => {
    const form = `envs.${verb}`;
    const fields = { env: now.env_id };
    trackFormSubmit(form, fields);
    return send().then(
      (refusal) => {
        if (refusal === null) trackFormSuccess(form, fields);
        else {
          trackFormError(form, fields);
          showError(`Could not ${verb} ${labelOf(now)} — ${causeOf(refusal)}`);
        }
        return refusal === null;
      },
      () => {
        trackFormError(form, fields);
        return false;
      },
    );
  };
}

const refusalOf = ({ done, reason, detail }: EnvironmentActSchema_ccd2dc9): Refusal | null => (done ? null : { reason, detail });

/** The acts on the fleet's environments. */
export function useEnvActs(): EnvActs {
  const fleetNow = useFleetNow();
  const stop = usePostEnvironmentsStopByEnvId();
  const kill = usePostEnvironmentsKillByEnvId();
  const restart = usePostEnvironmentsRestartByEnvId();
  const reset = usePostEnvironmentsResetByEnvId();
  const remove = useDeleteEnvironmentsByEnvId();
  const rename = usePostEnvironmentsRenameByEnvId();
  const sends: Record<WriteVerb, (envId: string) => Promise<EnvironmentActSchema_ccd2dc9>> = {
    stop: (env_id) => stop.mutateAsync({ path: { env_id } }),
    kill: (env_id) => kill.mutateAsync({ path: { env_id } }),
    restart: (env_id) => restart.mutateAsync({ path: { env_id } }),
    reset: (env_id) => reset.mutateAsync({ path: { env_id } }),
    delete: (env_id) => remove.mutateAsync({ path: { env_id } }),
  };
  return {
    fleetNow,
    warnings: async (verb, now) => {
      const result = await api.GET('/api/projects/ui/environments/{env_id}/warnings', { params: { path: { env_id: now.env_id } } });
      if (result.error) throw toApiError(result.error, result.response.status);
      return warningLines(verb, labelOf(now), result.data);
    },
    send: async (verb, now) => refusalOf(await sends[verb](now.env_id)),
    rename: async (now, name) => refusalOf(await rename.mutateAsync({ path: { env_id: now.env_id }, body: { name } })),
  };
}

/** The presses of one row's buttons, or of its menu, on `acts`. */
export function useEnvWrite(acts: EnvActs): EnvWrite {
  const press = usePress();
  const { showException } = useToast();
  const check = useEnvCheck(acts);
  const report = useReport();
  const send = (verb: WriteVerb, now: FleetEnvironment) => report(verb, now, () => acts.send(verb, now));
  const ask = (verb: WriteVerb, now: FleetEnvironment, open: (lines: string[]) => void): void => {
    const read = press.run(async () => {
      const lines = await acts.warnings(verb, now);
      if (verb !== 'stop') return [...lines, CONFIRMATIONS[verb]];
      if (lines.length > 0) return lines;
      // The fleet may have moved during the read: a press on a verb its state no longer offers sends nothing.
      const still = check(now, verb);
      if (still !== null) await send(verb, still);
      return null;
    }, `${READ}${verb}`);
    // Opened once the press has let go: while it holds, the question's act and Cancel are disabled.
    read?.then(
      (lines) => {
        if (lines !== null) open(lines);
      },
      (error: unknown) => showException(parseApiError(error), error),
    );
  };
  const reading = press.held?.startsWith(READ) === true ? press.held.slice(READ.length) : null;
  return {
    write: (verb, now) => press.run(() => send(verb, now), verb),
    ask,
    held: reading === null ? press.held : null,
    reading,
  };
}

/** Renames the environment as the fleet holds it now to the name as typed; a refusal is a toast. */
export function useEnvRename({ rename }: EnvActs): (now: FleetEnvironment, name: string) => void {
  const report = useReport();
  return (now, name) => {
    void report('rename', now, () => rename(now, name));
  };
}
