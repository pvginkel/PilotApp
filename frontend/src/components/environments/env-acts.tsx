/**
 * A row's buttons in the Environments popup (F177.6): KubeCoder's lifecycle slot (its
 * `vscode-desktop/lib/env-actions.ts`, `LIFECYCLE_SLOT`), by state: running Stop; stopped Start;
 * error Retry and Kill; provisioning, starting and stopping Kill; deleting none. Each is its
 * command's icon and title, "Stop Environment", named "<title>: <name>". Start and Retry are Pilot's
 * one start for a person (`use-env-starts.ts`), neither offered while one waits on KubeCoder's
 * answer. Stop and Kill are presses that write (F148), POST /api/environments/<env_id>/stop and
 * /kill: disabled at once, the spinner after a third of a second, until the controller answers.
 * Kill asks first in the app's one question (F177.8), "Kill <name>?" over KubeCoder's text, its act
 * in the danger's colour; landed, the question goes, refused, it stands. A refusal is a toast in
 * KubeCoder's words, "Could not <verb> <name> — <cause>", the cause the controller's
 * "<title> — <detail>" (F177.12). A press reads the fleet as the browser holds it first, as
 * KubeCoder's extension reads its own: on an environment it no longer holds it toasts "<name> is no
 * longer in the fleet.", on a verb its state no longer offers "<name> is <state> now — <Verb> is no
 * longer offered on it.", and sends nothing. A button that had the keyboard's focus as it was
 * pressed has it back once its press lands, and one the state takes away with the focus on it hands
 * it to the row's first button, or to the popup where the row has none. Their form events are
 * `envs.stop`'s and `envs.kill`'s: `success` where the controller took the act, `error` otherwise.
 */

import { useCallback, useLayoutEffect, useRef, type ComponentType, type RefObject, type SVGAttributes } from 'react';
import { Ban, Play, RotateCw } from 'lucide-react';
import { DebugStop } from '@/components/environments/env-icons';
import { AskPop } from '@/components/shared/ask';
import { BusyIcon } from '@/components/shared/busy-icon';
import { focusLost } from '@/components/shared/pop-sheet';
import { useAsk } from '@/hooks/use-ask';
import type { StartVerb } from '@/hooks/use-env-starts';
import { useFleetNow } from '@/hooks/use-fleet';
import { usePress } from '@/hooks/use-press';
import { useToast } from '@/hooks/use-toast';
import { usePostEnvironmentsKillByEnvId, usePostEnvironmentsStopByEnvId, type EnvironmentActSchema_ccd2dc9 } from '@/lib/api/generated/hooks';
import { labelOf, type FleetEnvironment } from '@/lib/fleet';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';
import { cn } from '@/lib/utils';

type Status = FleetEnvironment['status'];
type Verb = StartVerb | 'stop' | 'kill';
type WriteVerb = 'stop' | 'kill';
type Icon = ComponentType<SVGAttributes<SVGSVGElement>>;

const SLOT: Record<Status, readonly Verb[]> = {
  running: ['stop'],
  stopped: ['start'],
  error: ['retry', 'kill'],
  provisioning: ['kill'],
  starting: ['kill'],
  stopping: ['kill'],
  deleting: [],
};

/** Each button's command, KubeCoder's: its codicon, its title, and its label in a stale press's toast. */
const BUTTONS: Record<Verb, { icon: Icon; title: string; word: string }> = {
  start: { icon: Play, title: 'Start Environment', word: 'Start' },
  stop: { icon: DebugStop, title: 'Stop Environment', word: 'Stop' },
  retry: { icon: RotateCw, title: 'Retry Environment', word: 'Retry' },
  kill: { icon: Ban, title: 'Kill Environment', word: 'Kill' },
};

/** KubeCoder's confirmation of Kill (its `CONFIRMATIONS`), verbatim. */
const KILL_TEXT =
  "The pod is force-removed at zero grace to recover a stuck environment. The environment's storage, its address and its DNS name are kept, and it can be started again.";

/** A refusal's cause: the controller's title and detail, "<title> — <detail>", else "Failed". */
const causeOf = ({ reason, detail }: EnvironmentActSchema_ccd2dc9): string => (reason === null ? 'Failed' : detail === null ? reason : `${reason} — ${detail}`);

/** The environment as the fleet holds it now, where it still offers `verb`; else null, and a toast that says why. */
type Check = (environment: FleetEnvironment, verb: Verb) => FleetEnvironment | null;

function useCheck(): Check {
  const fleetNow = useFleetNow();
  const { showError } = useToast();
  return (environment, verb) => {
    const now = fleetNow()?.environments.find((candidate) => candidate.env_id === environment.env_id);
    if (now === undefined) {
      showError(`${labelOf(environment)} is no longer in the fleet.`);
      return null;
    }
    if (!SLOT[now.status].includes(verb)) {
      showError(`${labelOf(now)} is ${now.status} now — ${BUTTONS[verb].word} is no longer offered on it.`);
      return null;
    }
    return now;
  };
}

/** The ref a row's button takes: as the state takes it away with the focus on it, the row keeps the focus. */
type Held = (button: HTMLButtonElement | null) => (() => void) | undefined;

/**
 * The row's hold on the keyboard's focus: a button kept, at its press or as it went, has the focus
 * back once no press of the row's waits, where the focus is nowhere or on it; one gone gives it to
 * the row's first button, else the popup.
 */
function useKeptFocus(acts: RefObject<HTMLSpanElement | null>, busy: boolean) {
  const kept = useRef<HTMLElement | null>(null);
  useLayoutEffect(() => {
    const button = kept.current;
    if (button === null || busy) return;
    kept.current = null;
    if (!focusLost() && document.activeElement !== button) return;
    const to = button.isConnected ? button : (acts.current!.querySelector('button') ?? acts.current!.closest<HTMLElement>('.envpop'));
    to?.focus({ preventScroll: true });
  });
  const held = useCallback<Held>((button) => {
    if (button === null) return undefined;
    return () => {
      if (document.activeElement === button) kept.current = button;
    };
  }, []);
  return {
    keep: (button: HTMLElement) => {
      kept.current = button;
    },
    held,
  };
}

interface RowActsProps {
  environment: FleetEnvironment;
  /** A Start or a Retry of it waits on KubeCoder's answer. */
  starting: boolean;
  /** Start's and Retry's press, on the environment as the fleet holds it now. */
  onStart: (environment: FleetEnvironment, verb: StartVerb) => void;
  /** The row's: a button's is `<testId>.<verb>`, Kill's question `<testId>.kill.ask`. */
  testId: string;
}

export function RowActs({ environment, starting, onStart, testId }: RowActsProps) {
  const check = useCheck();
  const { showError } = useToast();
  const press = usePress();
  const stop = usePostEnvironmentsStopByEnvId();
  const kill = usePostEnvironmentsKillByEnvId();
  const acts = useRef<HTMLSpanElement>(null);
  const focus = useKeptFocus(acts, press.held !== null);
  const name = labelOf(environment);

  /** The act on the environment as the fleet holds it now: whether the controller took it; null where another press waits. */
  const write = (verb: WriteVerb, now: FleetEnvironment): Promise<boolean> | null => {
    const form = `envs.${verb}`;
    const fields = { env: now.env_id };
    return press.run(() => {
      trackFormSubmit(form, fields);
      return (verb === 'stop' ? stop : kill).mutateAsync({ path: { env_id: now.env_id } }).then(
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

  const pressed = (verb: Exclude<Verb, 'kill'>, button: HTMLButtonElement) => {
    const now = check(environment, verb);
    if (now === null) return;
    if (verb !== 'stop') {
      onStart(now, verb);
      return;
    }
    if (document.activeElement === button) focus.keep(button);
    void write(verb, now);
  };

  const verbs = SLOT[environment.status].filter((verb) => !(starting && (verb === 'start' || verb === 'retry')));
  return (
    <span ref={acts} className="ek-acts">
      {verbs.map((verb) => {
        const { icon: Glyph, title } = BUTTONS[verb];
        if (verb === 'kill') {
          return (
            <Kill
              key={verb}
              environment={environment}
              name={name}
              check={check}
              write={write}
              pending={press.held === verb}
              held={focus.held}
              testId={testId}
            />
          );
        }
        const busy = press.held === verb;
        return (
          <button
            key={verb}
            ref={focus.held}
            type="button"
            className="btn btn-ghost btn-sm btn-icon"
            title={title}
            aria-label={`${title}: ${name}`}
            disabled={busy}
            onClick={(event) => pressed(verb, event.currentTarget)}
            data-verb={verb}
            data-testid={`${testId}.${verb}`}
          >
            <BusyIcon busy={busy}>
              <Glyph className="icon" aria-hidden="true" />
            </BusyIcon>
          </button>
        );
      })}
    </span>
  );
}

interface KillProps {
  environment: FleetEnvironment;
  name: string;
  check: Check;
  write: (verb: WriteVerb, now: FleetEnvironment) => Promise<boolean> | null;
  pending: boolean;
  held: Held;
  testId: string;
}

/** Kill, which asks first: its press reads the fleet before the question opens, and again as the act is pressed. */
function Kill({ environment, name, check, write, pending, held, testId }: KillProps) {
  const ask = useAsk();
  const { anchor } = ask;
  const ref = useCallback(
    (button: HTMLButtonElement | null) => {
      anchor(button);
      return held(button);
    },
    [anchor, held],
  );
  const { icon: Glyph, title } = BUTTONS.kill;
  return (
    <>
      <button
        ref={ref}
        type="button"
        className={cn('btn btn-ghost btn-sm btn-icon', ask.open && 'asking')}
        title={title}
        aria-label={`${title}: ${name}`}
        {...ask.trigger}
        onClick={() => {
          if (check(environment, 'kill') !== null) ask.trigger.onClick();
        }}
        data-verb="kill"
        data-testid={`${testId}.kill`}
      >
        <Glyph className="icon" aria-hidden="true" />
      </button>
      <AskPop
        ask={ask}
        label="Kill"
        icon={Ban}
        tone="danger"
        title={`Kill ${name}`}
        head={`Kill ${name}?`}
        lines={[KILL_TEXT]}
        pending={pending}
        onAct={() => {
          const now = check(environment, 'kill');
          if (now === null) return;
          void write('kill', now)?.then((done) => {
            if (done) ask.drop();
          });
        }}
        testId={`${testId}.kill.ask`}
      />
    </>
  );
}
