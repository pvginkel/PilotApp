/**
 * What the Environments popup's acts share, its row's buttons and its menu's verbs alike (F177.6,
 * F177.7, F177.12): the popup holds what they read and write (`useEnvActs`) and hands it to its
 * rows, where a row's buttons and its menu each keep their own press (`useEnvWrite`). A press reads
 * the fleet as the browser holds it first: on an environment it no longer holds it toasts "<name>
 * is no longer in the fleet.", on a verb its state no longer offers
 * "<name> is <state> now — <Verb> is no longer offered on it.", and sends nothing. An act that
 * writes is the app's one press (F148), and a refusal is a toast in KubeCoder's words, "Could not
 * <verb> <name> — <cause>", the cause the controller's "<title> — <detail>". Its form event is
 * `envs.<verb>`'s: `success` where the controller took the act, `error` otherwise. An act that asks
 * first, and Stop, which asks under a warning of Pilot's alone, reads Pilot's warnings on it from
 * the record as its question opens (F177.9), GET /api/environments/<env_id>/warnings, as the app's
 * one press: its question says them before KubeCoder's text, and Stop under none writes in the same
 * press, asking nothing, once the fleet read again as the warnings land still offers it. Rename (F177.11) reads no warnings and is no press: its field has gone by
 * the time it writes, POST /api/environments/<env_id>/rename with the name as typed, so it waits on
 * no other press.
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
import { labelOf, type FleetEnvironment } from '@/lib/fleet';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';
import { parseApiError } from '@/lib/utils/error-parsing';

/** The acts that write and answer done or the controller's refusal, each of which a warning of Pilot's goes with. */
type WriteVerb = 'stop' | 'kill' | 'restart' | 'reset' | 'delete';

/** The key of a press that reads the warnings on an act, before the verb. */
const READ = 'read:';

/** The environment as the fleet holds it now, where it still offers `verb`; else null, and a toast that says why. */
export type EnvCheck = (environment: FleetEnvironment, verb: RowVerb) => FleetEnvironment | null;

export function useEnvCheck(): EnvCheck {
  const fleetNow = useFleetNow();
  const { showError } = useToast();
  return (environment, verb) => {
    const now = fleetNow()?.environments.find((candidate) => candidate.env_id === environment.env_id);
    if (now === undefined) {
      showError(`${labelOf(environment)} is no longer in the fleet.`);
      return null;
    }
    if (!offers(now.status, verb)) {
      showError(`${labelOf(now)} is ${now.status} now — ${VERB_WORDS[verb]} is no longer offered on it.`);
      return null;
    }
    return now;
  };
}

/** A refusal's or a failed read's cause: the controller's title and detail, "<title> — <detail>", else "Failed". */
export const causeOf = ({ reason, detail }: { reason: string | null; detail: string | null }): string =>
  reason === null ? 'Failed' : detail === null ? reason : `${reason} — ${detail}`;

/** Sends the act on the environment by its id. */
type Send = (envId: string) => Promise<EnvironmentActSchema_ccd2dc9>;

/** What a press on an environment reads and writes. */
export interface EnvActs {
  check: EnvCheck;
  /** Pilot's warnings on the act, read from the record, each a line of its question; refused where the read fails. */
  warnings: (verb: WriteVerb, now: FleetEnvironment) => Promise<string[]>;
  /** Writes the act on the environment as the fleet holds it now: whether the controller took it, its refusal toasted by then. */
  send: (verb: WriteVerb, now: FleetEnvironment) => Promise<boolean>;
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
function useReport(): (verb: WriteVerb | 'rename', now: FleetEnvironment, send: Send) => Promise<boolean> {
  const { showError } = useToast();
  return (verb, now, send) => {
    const form = `envs.${verb}`;
    const fields = { env: now.env_id };
    trackFormSubmit(form, fields);
    return send(now.env_id).then(
      (answer) => {
        if (answer.done) trackFormSuccess(form, fields);
        else {
          trackFormError(form, fields);
          showError(`Could not ${verb} ${labelOf(now)} — ${causeOf(answer)}`);
        }
        return answer.done;
      },
      () => {
        trackFormError(form, fields);
        return false;
      },
    );
  };
}

/** The acts on the fleet's environments. */
export function useEnvActs(): EnvActs {
  const check = useEnvCheck();
  const report = useReport();
  const stop = usePostEnvironmentsStopByEnvId();
  const kill = usePostEnvironmentsKillByEnvId();
  const restart = usePostEnvironmentsRestartByEnvId();
  const reset = usePostEnvironmentsResetByEnvId();
  const remove = useDeleteEnvironmentsByEnvId();
  const sends: Record<WriteVerb, Send> = {
    stop: (env_id) => stop.mutateAsync({ path: { env_id } }),
    kill: (env_id) => kill.mutateAsync({ path: { env_id } }),
    restart: (env_id) => restart.mutateAsync({ path: { env_id } }),
    reset: (env_id) => reset.mutateAsync({ path: { env_id } }),
    delete: (env_id) => remove.mutateAsync({ path: { env_id } }),
  };
  return {
    check,
    warnings: async (verb, now) => {
      const result = await api.GET('/api/environments/{env_id}/warnings', { params: { path: { env_id: now.env_id } } });
      if (result.error) throw toApiError(result.error, result.response.status);
      return warningLines(verb, labelOf(now), result.data);
    },
    send: (verb, now) => report(verb, now, sends[verb]),
  };
}

/** The presses of one row's buttons, or of its menu, on `acts`. */
export function useEnvWrite({ check, warnings, send }: EnvActs): EnvWrite {
  const press = usePress();
  const { showException } = useToast();
  const ask = (verb: WriteVerb, now: FleetEnvironment, open: (lines: string[]) => void): void => {
    const read = press.run(async () => {
      const lines = await warnings(verb, now);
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
export function useEnvRename(): (now: FleetEnvironment, name: string) => void {
  const rename = usePostEnvironmentsRenameByEnvId();
  const report = useReport();
  return (now, name) => {
    void report('rename', now, (env_id) => rename.mutateAsync({ path: { env_id }, body: { name } }));
  };
}
