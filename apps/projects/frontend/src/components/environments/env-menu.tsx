/**
 * A row's menu in the Environments popup (F177.7): KubeCoder's `CONTEXT_MENU` (`env-actions.ts`) by
 * state, the app's menu (`menu.tsx`) with the verbs as words: running Restart, Delete and Rename;
 * stopped Reset, Delete and Rename; error, provisioning and starting Delete and Rename; stopping
 * Rename; deleting Delete. It stands in the page's body: under the ⋯ at the row's right end, at the
 * pointer on a right-click, under the row from its left on Shift+F10 or the menu key, and under the
 * row at its right end on a phone's tap, kept 8 px inside the window and over where it opened where
 * the room under it is short. A press outside it closes it and does what it does, but on what opens
 * and closes a row's menu itself, the ⋯ and on a phone a row off its buttons, and on a toast, which
 * the popup takes as no press outside it either. Esc closes it, the focus back where it came from.
 *
 * Restart, Reset and Delete ask first in the app's one question (F177.8), "<Verb> <name>?" over
 * Pilot's warnings on it, read from the record as it is pressed (F177.9), and KubeCoder's text, its
 * act in the danger's colour, the menu shrinking to the verb with the question under it. Its act is
 * a press that writes (F148), POST /api/projects/ui/environments/<env_id>/restart and /reset, and
 * DELETE /api/projects/ui/environments/<env_id>: landed, the question and the menu go, a Delete
 * KubeCoder answers with the environment already gone among them, with no toast; refused, a toast
 * and the question stands (`use-env-acts.ts`). A press on the verb or its act reads the fleet
 * first, the verb then disabled while the warnings are read, the spinner after a third of a second,
 * and on an environment it no longer holds, or a verb its state no longer offers, toasts and sends
 * nothing. Cancel or a press outside the question closes the menu with it; Esc drops the question
 * alone. Rename asks nothing: its press reads the fleet too, then closes the menu and puts the
 * name's field in the row (`env-rename.tsx`, F177.11).
 */

import { useEffect, useLayoutEffect, useRef, useState, type SyntheticEvent } from 'react';
import { createPortal } from 'react-dom';
import { RefreshCw, RotateCcw, Trash2, type LucideIcon } from 'lucide-react';
import { AskPop } from '@/components/shared/ask';
import { BusyIcon } from '@/components/shared/busy-icon';
import { MenuPop } from '@/components/shared/menu';
import { useAsk } from '@/hooks/use-ask';
import { useEnvCheck, useEnvWrite, type EnvActs, type EnvCheck, type EnvWrite } from '@/hooks/use-env-acts';
import { CONTEXT_MENU, VERB_WORDS, type ContextMenuVerb } from '@/lib/env-actions';
import { labelOf, type FleetEnvironment } from '@/lib/fleet';
import { useEscape } from '@/lib/keys';
import { cn } from '@/lib/utils';
import { cssPx } from '@/lib/zoom';

/** Where a row's menu opens: under what was pressed, at its right end, or at a point in the page's pixels. */
export type MenuAt = { anchor: HTMLElement } | { x: number; y: number };

/** The menu's distance from what it opens under, and the least it keeps from the window's edge, in pixels. */
const GAP = 4;
const EDGE = 8;

/** The menu's verbs that ask first. */
type AskedVerb = Exclude<ContextMenuVerb, 'rename'>;

/** The question's act's icon, the mockup's. */
const ICONS: Record<AskedVerb, LucideIcon> = { restart: RefreshCw, reset: RotateCcw, delete: Trash2 };

/** A press that leaves the menu to what it pressed: a toast, or what opens or closes a row's menu itself, a ⋯, or on a phone a row off its buttons. */
const leaves = (target: Element, phone: boolean) =>
  target.closest('[data-toast-id]') !== null ||
  target.closest('.envpop .ek-more') !== null ||
  (phone && target.closest('.envpop .ek-row') !== null && target.closest('button, a, input') === null);

// A press in the menu, or in its question, reaches nothing the menu stands over: not the popup's
// press outside it, nor the row's right-click.
const kept = (event: SyntheticEvent) => event.stopPropagation();

interface RowMenuProps {
  environment: FleetEnvironment;
  /** What its verbs read and write. */
  acts: EnvActs;
  at: MenuAt;
  phone: boolean;
  onClose: () => void;
  /** Rename's press: the name's field in the row. */
  onRename: () => void;
  /** Where the focus goes as it closes where what had it is gone. */
  fallback: () => HTMLElement | null;
  /** The row's: the menu's is `<testId>.menu`, a verb's `<testId>.menu.<verb>` and its question `<testId>.menu.<verb>.ask`. */
  testId: string;
}

export function RowMenu({ environment, acts, at, phone, onClose, onRename, fallback, testId }: RowMenuProps) {
  const check = useEnvCheck(acts);
  const press = useEnvWrite(acts);
  const holder = useRef<HTMLDivElement>(null);
  const closing = useRef(onClose);
  useLayoutEffect(() => {
    closing.current = onClose;
  });
  useEscape('menu', true, onClose);
  useLayoutEffect(() => place(holder.current!, at), [at]);
  useEffect(() => {
    const pressAway = (event: PointerEvent) => {
      if (!leaves(event.target as Element, phone)) closing.current();
    };
    document.addEventListener('pointerdown', pressAway);
    return () => document.removeEventListener('pointerdown', pressAway);
  }, [phone]);
  const name = labelOf(environment);
  return createPortal(
    <div
      ref={holder}
      className="ek-menu-at"
      onPointerDown={kept}
      onContextMenu={(event) => {
        event.preventDefault();
        event.stopPropagation();
      }}
    >
      <MenuPop label={`Actions on ${name}`} className="ek-menu" onClose={onClose} fallback={fallback} testId={`${testId}.menu`}>
        {CONTEXT_MENU[environment.status].map((verb) =>
          verb === 'rename' ? (
            <button
              key={verb}
              type="button"
              role="menuitem"
              className="menu-item"
              onClick={() => {
                if (check(environment, verb) === null) return;
                onClose();
                onRename();
              }}
              data-verb={verb}
              data-testid={`${testId}.menu.${verb}`}
            >
              {VERB_WORDS[verb]}
            </button>
          ) : (
            <Verb
              key={verb}
              verb={verb}
              environment={environment}
              name={name}
              check={check}
              press={press}
              onClose={onClose}
              testId={`${testId}.menu`}
            />
          ),
        )}
      </MenuPop>
    </div>,
    document.body,
  );
}

interface VerbProps {
  verb: AskedVerb;
  environment: FleetEnvironment;
  name: string;
  check: EnvCheck;
  press: EnvWrite;
  onClose: () => void;
  testId: string;
}

/**
 * A verb of the menu, which reads Pilot's warnings as it is pressed and asks first: its press reads
 * the fleet before it reads them, and again as the act is pressed.
 */
function Verb({ verb, environment, name, check, press, onClose, testId }: VerbProps) {
  const ask = useAsk();
  const { anchor } = ask;
  const [lines, setLines] = useState<readonly string[]>([]);
  const word = VERB_WORDS[verb];
  const busy = press.reading === verb;
  return (
    <>
      <button
        ref={anchor}
        type="button"
        role="menuitem"
        className={cn('menu-item', ask.open && 'asking')}
        disabled={busy}
        {...ask.trigger}
        onClick={() => {
          if (ask.open) {
            ask.trigger.onClick();
            return;
          }
          const now = check(environment, verb);
          if (now === null) return;
          press.ask(verb, now, (read) => {
            setLines(read);
            ask.trigger.onClick();
          });
        }}
        data-verb={verb}
        data-testid={`${testId}.${verb}`}
      >
        <BusyIcon busy={busy} />
        {word}
      </button>
      <AskPop
        ask={ask}
        label={word}
        icon={ICONS[verb]}
        tone="danger"
        title={`${word} ${name}`}
        head={`${word} ${name}?`}
        lines={lines}
        pending={press.held === verb}
        onAct={() => {
          const now = check(environment, verb);
          if (now === null) return;
          void press.write(verb, now)?.then((done) => {
            if (done) onClose();
          });
        }}
        onPressAway={onClose}
        testId={`${testId}.${verb}.ask`}
      />
    </>
  );
}

/** An element's box in the window, in the page's pixels. */
function pageBox(element: Element): { left: number; right: number; top: number; bottom: number } {
  const { left, right, top, bottom } = element.getBoundingClientRect();
  return { left: cssPx(left), right: cssPx(right), top: cssPx(top), bottom: cssPx(bottom) };
}

/**
 * The menu under what it opens under, at its right end, or at the point, kept inside the window;
 * over it, or over the point, where the room under it is short.
 */
function place(menu: HTMLElement, at: MenuAt): void {
  const [width, height] = [cssPx(document.documentElement.clientWidth), cssPx(document.documentElement.clientHeight)];
  const anchored = 'anchor' in at;
  const box = anchored ? pageBox(at.anchor) : { left: at.x, right: at.x, top: at.y, bottom: at.y };
  const gap = anchored ? GAP : 0;
  const left = anchored ? box.right - menu.offsetWidth : box.left;
  const top = box.bottom + gap;
  menu.style.left = `${Math.max(EDGE, Math.min(width - menu.offsetWidth - EDGE, left))}px`;
  menu.style.top = `${top + menu.offsetHeight > height - EDGE ? Math.max(EDGE, box.top - gap - menu.offsetHeight) : top}px`;
}
