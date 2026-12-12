/**
 * What the Environments popup's acts share, its row's buttons and its menu's verbs alike (F177.6,
 * F177.7, F177.12). A press reads the fleet as the browser holds it first: on an environment it no
 * longer holds it toasts "<name> is no longer in the fleet.", on a verb its state no longer offers
 * "<name> is <state> now — <Verb> is no longer offered on it.", and sends nothing. An act that
 * writes is the app's one press (F148), and a refusal is a toast in KubeCoder's words, "Could not
 * <verb> <name> — <cause>", the cause the controller's "<title> — <detail>". Its form event is
 * `envs.<verb>`'s: `success` where the controller took the act, `error` otherwise.
 */

import { useFleetNow } from '@/hooks/use-fleet';
import { usePress } from '@/hooks/use-press';
import { useToast } from '@/hooks/use-toast';
import type { EnvironmentActSchema_ccd2dc9 } from '@/lib/api/generated/hooks';
import { offers, VERB_WORDS, type RowVerb } from '@/lib/env-actions';
import { labelOf, type FleetEnvironment } from '@/lib/fleet';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

/** The acts that write and answer done or the controller's refusal. */
type WriteVerb = 'stop' | 'kill' | 'restart' | 'reset' | 'delete';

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

/** A refusal's cause: the controller's title and detail, "<title> — <detail>", else "Failed". */
const causeOf = ({ reason, detail }: EnvironmentActSchema_ccd2dc9): string => (reason === null ? 'Failed' : detail === null ? reason : `${reason} — ${detail}`);

/** Sends the act on the environment by its id. */
export type Send = (envId: string) => Promise<EnvironmentActSchema_ccd2dc9>;

interface EnvWrite {
  /** The act on the environment as the fleet holds it now: whether the controller took it; null where another press waits. */
  write: (verb: WriteVerb, now: FleetEnvironment, send: Send) => Promise<boolean> | null;
  /** The verb whose press of this hook's waits; null while none does. */
  held: string | null;
}

export function useEnvWrite(): EnvWrite {
  const press = usePress();
  const { showError } = useToast();
  const write = (verb: WriteVerb, now: FleetEnvironment, send: Send): Promise<boolean> | null => {
    const form = `envs.${verb}`;
    const fields = { env: now.env_id };
    return press.run(() => {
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
    }, verb);
  };
  return { write, held: press.held };
}
