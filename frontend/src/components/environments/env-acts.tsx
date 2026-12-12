/**
 * A row's buttons in the Environments popup (F177.6): KubeCoder's lifecycle slot (`env-actions.ts`),
 * by state: running Stop; stopped Start; error Retry and Kill; provisioning, starting and stopping
 * Kill; deleting none. Each is its command's icon and title, "Stop Environment", named
 * "<title>: <name>". Start and Retry are Pilot's one start for a person (`use-env-starts.ts`), Start
 * not offered while one waits on KubeCoder's answer, as KubeCoder's list marks Start alone. Stop and Kill are presses that write
 * (F148), POST /api/environments/<env_id>/stop and /kill: disabled at once, the spinner after a
 * third of a second, until the controller answers. Each reads Pilot's warnings on it first
 * (F177.9), the same press: Kill asks first in the app's one question (F177.8), "Kill <name>?" over
 * the warnings and KubeCoder's text, and Stop asks "Stop <name>?" over the warnings where a work
 * item runs there or it is the store, else stops; the act in the danger's colour; landed, the
 * question goes, refused, it stands. A press reads the fleet first, and a refusal is a toast
 * (`use-env-acts.ts`, F177.12). After them, off a phone, the ⋯, "More Actions…", which opens and
 * closes the row's menu (F177.7) where its state offers a verb there. A button that had the
 * keyboard's focus as it was pressed has it back once its press lands, and one the state takes away
 * with the focus on it hands it to the row's first button, or to the popup where the row has none.
 */

import { useCallback, useLayoutEffect, useRef, useState, type ComponentType, type RefObject, type SVGAttributes } from 'react';
import { Ban, Ellipsis, Play, RotateCw } from 'lucide-react';
import { DebugStop } from '@/components/environments/env-icons';
import { AskPop } from '@/components/shared/ask';
import { BusyIcon } from '@/components/shared/busy-icon';
import { focusLost } from '@/components/shared/pop-sheet';
import { useAsk } from '@/hooks/use-ask';
import { useEnvCheck, useEnvWrite, type EnvCheck, type EnvWrite, type Send } from '@/hooks/use-env-acts';
import type { StartVerb } from '@/hooks/use-env-starts';
import { usePostEnvironmentsKillByEnvId, usePostEnvironmentsStopByEnvId } from '@/lib/api/generated/hooks';
import { LIFECYCLE_SLOT, VERB_WORDS, type LifecycleVerb } from '@/lib/env-actions';
import { labelOf, type FleetEnvironment } from '@/lib/fleet';
import { cn } from '@/lib/utils';

/** The buttons that ask first, Stop under a warning of Pilot's alone. */
type AskedVerb = 'stop' | 'kill';
type Icon = ComponentType<SVGAttributes<SVGSVGElement>>;

/** Each button's command, KubeCoder's: its codicon and its title. */
const BUTTONS: Record<LifecycleVerb, { icon: Icon; title: string }> = {
  start: { icon: Play, title: 'Start Environment' },
  stop: { icon: DebugStop, title: 'Stop Environment' },
  retry: { icon: RotateCw, title: 'Retry Environment' },
  kill: { icon: Ban, title: 'Kill Environment' },
};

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

/** The row's menu, behind its ⋯: open, and the ⋯'s press. */
interface MoreProps {
  open: boolean;
  onToggle: (more: HTMLButtonElement) => void;
}

interface RowActsProps {
  environment: FleetEnvironment;
  /** A Start or a Retry of it waits on KubeCoder's answer. */
  starting: boolean;
  /** Start's and Retry's press, on the environment as the fleet holds it now. */
  onStart: (environment: FleetEnvironment, verb: StartVerb) => void;
  /** The ⋯, where the row has one: off a phone, its state offering a verb in the menu. */
  more: MoreProps | null;
  /** The row's: a button's is `<testId>.<verb>`, the ⋯'s `<testId>.more`, Stop's and Kill's questions `<testId>.<verb>.ask`. */
  testId: string;
}

export function RowActs({ environment, starting, onStart, more, testId }: RowActsProps) {
  const check = useEnvCheck();
  const acts = useEnvWrite();
  const stop = usePostEnvironmentsStopByEnvId();
  const kill = usePostEnvironmentsKillByEnvId();
  const row = useRef<HTMLSpanElement>(null);
  const { keep, held } = useKeptFocus(row, acts.held !== null || acts.reading !== null);
  const name = labelOf(environment);
  const sends: Record<AskedVerb, Send> = {
    stop: (env_id) => stop.mutateAsync({ path: { env_id } }),
    kill: (env_id) => kill.mutateAsync({ path: { env_id } }),
  };

  // KubeCoder's list marks Start alone: a Retry waiting keeps Retry offered.
  const verbs = LIFECYCLE_SLOT[environment.status].filter((verb) => !(starting && verb === 'start'));
  return (
    <span ref={row} className="ek-acts">
      {verbs.map((verb) => {
        if (verb === 'stop' || verb === 'kill') {
          return (
            <Asked
              key={verb}
              verb={verb}
              environment={environment}
              name={name}
              check={check}
              acts={acts}
              send={sends[verb]}
              keep={keep}
              held={held}
              testId={testId}
            />
          );
        }
        const { icon: Glyph, title } = BUTTONS[verb];
        return (
          <button
            key={verb}
            ref={held}
            type="button"
            className="btn btn-ghost btn-sm btn-icon"
            title={title}
            aria-label={`${title}: ${name}`}
            onClick={() => {
              const now = check(environment, verb);
              if (now !== null) onStart(now, verb);
            }}
            data-verb={verb}
            data-testid={`${testId}.${verb}`}
          >
            <Glyph className="icon" aria-hidden="true" />
          </button>
        );
      })}
      {more !== null && (
        <button
          ref={held}
          type="button"
          className="btn btn-ghost btn-sm btn-icon ek-more"
          title="More Actions…"
          aria-label={`More actions on ${name}`}
          aria-haspopup="menu"
          aria-expanded={more.open}
          onClick={(event) => more.onToggle(event.currentTarget)}
          data-verb="more"
          data-testid={`${testId}.more`}
        >
          <Ellipsis className="icon" aria-hidden="true" />
        </button>
      )}
    </span>
  );
}

interface AskedProps {
  verb: AskedVerb;
  environment: FleetEnvironment;
  name: string;
  check: EnvCheck;
  acts: EnvWrite;
  send: Send;
  keep: (button: HTMLElement) => void;
  held: Held;
  testId: string;
}

/**
 * Stop or Kill, which reads Pilot's warnings as it is pressed and asks first, Stop under a warning
 * alone: its press reads the fleet before it reads them, and again as the act is pressed.
 */
function Asked({ verb, environment, name, check, acts, send, keep, held, testId }: AskedProps) {
  const ask = useAsk();
  const { anchor } = ask;
  const [lines, setLines] = useState<readonly string[]>([]);
  const ref = useCallback(
    (button: HTMLButtonElement | null) => {
      anchor(button);
      return held(button);
    },
    [anchor, held],
  );
  const { icon: Glyph, title } = BUTTONS[verb];
  const word = VERB_WORDS[verb];
  const busy = acts.reading === verb;
  return (
    <>
      <button
        ref={ref}
        type="button"
        className={cn('btn btn-ghost btn-sm btn-icon', ask.open && 'asking')}
        title={title}
        aria-label={`${title}: ${name}`}
        disabled={busy}
        {...ask.trigger}
        onClick={(event) => {
          if (ask.open) {
            ask.trigger.onClick();
            return;
          }
          const now = check(environment, verb);
          if (now === null) return;
          if (document.activeElement === event.currentTarget) keep(event.currentTarget);
          acts.ask(
            verb,
            now,
            (read) => {
              setLines(read);
              ask.trigger.onClick();
            },
            send,
          );
        }}
        data-verb={verb}
        data-testid={`${testId}.${verb}`}
      >
        <BusyIcon busy={busy}>
          <Glyph className="icon" aria-hidden="true" />
        </BusyIcon>
      </button>
      <AskPop
        ask={ask}
        label={word}
        icon={Glyph}
        tone="danger"
        title={`${word} ${name}`}
        head={`${word} ${name}?`}
        lines={lines}
        pending={acts.held === verb}
        onAct={() => {
          const now = check(environment, verb);
          if (now === null) return;
          void acts.write(verb, now, send)?.then((done) => {
            if (done) ask.drop();
          });
        }}
        testId={`${testId}.${verb}.ask`}
      />
    </>
  );
}
