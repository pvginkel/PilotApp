/**
 * The environment picker (F176): one component that picks where a chat runs, its switches set where
 * it opens (F176.13), in the session log's frame (`pop-sheet.tsx`, F176.1) in two forms. The modal
 * stands over its host, 420 by 440 px and centred in it, with no backdrop, its cross, Esc, a press
 * outside it and a press on what opened it closing it; the page form is the same frame standing on
 * a page with nothing picked, with no cross, and closes on nothing. Each opens on your environments
 * with no text; the page form stays as it was left until its page takes it away.
 *
 * Its head (F176.2): "Environment" on your environments and while text is typed; on the managed
 * ones the arrow back and "Managed environments". Under it the find field (F176.5), "Find an
 * environment", focused as the modal opens and on the page only on a press, matching the name and
 * the id, case-blind, as you type, over both lists at once, yours first, then the managed ones under
 * their heading. With no text your environments (F176.3), those no client manages, under no
 * heading, and under the list, always in view, the row that swaps them for the managed ones, with
 * their count, all in KubeCoder's order. A row is the glyph (`env-glyph.tsx`) and the name, or the
 * id in mono, the id the tooltip of a named row; the rows follow the fleet while it shows, the
 * highlight and the scroll kept (`use-fleet.ts`). With the Pilot row's switch, New chat's, "Chat with
 * Pilot" stands first over your environments and first in a search its words match, never on the
 * managed ones; its pick is taken at once (F176.4).
 *
 * Its keys (F176.11), the field's: ↓ and ↑ move a highlight over the Pilot row, the environments and
 * the swap row; Enter picks the row highlighted, or swaps on the swap row; text typed highlights the
 * first row; Esc in the modal closes it, the focus back on what opened it, and on the page clears
 * the text, then goes back from the managed ones to yours.
 *
 * On a phone the modal is a view of its own (F176.12): the whole screen with no edge, shadow or
 * cross, its head a view's, the arrow back at its left going back a level and on your environments
 * closing it, as Esc does; its opener keeps it in the browser's history, which Back takes off.
 */

import { useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react';
import { ArrowLeft, ChevronRight, FolderCog, Search } from 'lucide-react';
import { EnvGlyph } from '@/components/environments/env-glyph';
import { PilotIcon } from '@/components/shared/pilot-icon';
import { PopSheet } from '@/components/shared/pop-sheet';
import { useFleet } from '@/hooks/use-fleet';
import { usePhone } from '@/hooks/use-phone';
import { useEscape } from '@/lib/keys';
import { labelOf, matches, named, splitFleet, type FleetEnvironment } from '@/lib/fleet';
import { cn } from '@/lib/utils';
import './environments.css';

/** What a pick yields to what opened the picker: a Pilot chat, from the Pilot row. */
export type Pick = { pilot: true };

/** The Pilot row's label, which the find field matches as it does a name. */
const PILOT_LABEL = 'Chat with Pilot';

/** The rows the keys move over: the Pilot row, an environment by its id, the swap row. */
type RowKey = 'pilot' | `e:${string}` | 'through';

interface EnvPickerProps {
  /** The modal over its host, or the frame standing on its page. */
  form: 'modal' | 'page';
  /** New chat's switch: "Chat with Pilot" first. */
  pilot: boolean;
  onPick: (pick: Pick) => void;
  /** The modal's closing: its cross, Esc, a press outside it, and on a phone its arrow on your environments. */
  onClose?: () => void;
  /** What opened the modal, pressed again: its click closes it. */
  opener?: (target: Element) => boolean;
  testId: string;
}

export function EnvPicker({ form, pilot, onPick, onClose, opener, testId }: EnvPickerProps) {
  const modal = form === 'modal';
  const phone = usePhone();
  // On a phone the modal is a view: no cross and no press outside, its arrow and Esc closing it.
  const view = modal && phone;
  const fleet = useFleet();
  const { mine, managed } = splitFleet(fleet?.environments ?? []);
  const [managedView, setManagedView] = useState(false);
  const [text, setText] = useState('');
  const [chosen, setChosen] = useState<RowKey | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);
  // The highlight moved by a key, which scrolls it into view.
  const moved = useRef(false);

  const finding = text.trim() !== '';
  const pilotShown = pilot && (finding ? PILOT_LABEL.toLowerCase().includes(text.trim().toLowerCase()) : !managedView);
  const yours = finding ? mine.filter((environment) => matches(environment, text)) : managedView ? [] : mine;
  const theirs = finding ? managed.filter((environment) => matches(environment, text)) : managedView ? managed : [];
  const through = !finding && !managedView;
  const keys: RowKey[] = [
    ...(pilotShown ? (['pilot'] as const) : []),
    ...[...yours, ...theirs].map((environment): RowKey => `e:${environment.env_id}`),
    ...(through ? (['through'] as const) : []),
  ];
  const highlight = chosen !== null && keys.includes(chosen) ? chosen : finding ? (keys[0] ?? null) : null;
  const back = !finding && managedView;

  useLayoutEffect(() => {
    if (modal) field.current!.focus({ preventScroll: true });
  }, [modal]);
  useLayoutEffect(() => {
    if (!moved.current) return;
    moved.current = false;
    frame.current!.querySelector('.ep-row.hl')?.scrollIntoView({ block: 'nearest' });
  }, [highlight]);
  useEscape('overlay', view, () => onClose!());

  const switchTo = (toManaged: boolean) => {
    setManagedView(toManaged);
    setChosen(null);
    list.current!.scrollTop = 0;
    if (modal || frame.current!.contains(document.activeElement)) field.current!.focus({ preventScroll: true });
  };
  const goBack = () => {
    if (back) switchTo(false);
    else onClose!();
  };
  const act = (key: RowKey) => {
    if (key === 'through') switchTo(true);
    else if (key === 'pilot') onPick({ pilot: true });
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (keys.length === 0) return;
      const at = highlight === null ? -1 : keys.indexOf(highlight);
      const next = event.key === 'ArrowDown' ? (at < 0 ? 0 : Math.min(keys.length - 1, at + 1)) : at <= 0 ? 0 : at - 1;
      moved.current = true;
      setChosen(keys[next]);
    } else if (event.key === 'Enter') {
      event.preventDefault();
      if (highlight !== null) act(highlight);
    } else if (event.key === 'Escape') {
      if (modal) {
        event.preventDefault();
        onClose!();
      } else if (text !== '') {
        event.preventDefault();
        setText('');
        setChosen(null);
      } else if (managedView) {
        event.preventDefault();
        switchTo(false);
      }
    }
  };

  const row = (environment: FleetEnvironment) => {
    const key: RowKey = `e:${environment.env_id}`;
    return (
      <button
        key={key}
        type="button"
        className={cn('ep-row', highlight === key && 'hl')}
        role="option"
        aria-selected={highlight === key}
        title={named(environment) ? environment.env_id : undefined}
        data-env-id={environment.env_id}
        data-testid={`${testId}.env`}
      >
        <EnvGlyph running={environment.status === 'running'} />
        <span className={cn('ep-name', !named(environment) && 'mono')}>{labelOf(environment)}</span>
      </button>
    );
  };

  return (
    <PopSheet
      className={cn('env-picker', modal ? 'modal' : 'page', view && 'phone')}
      back={
        (back || view) && (
          <button
            type="button"
            className={cn('btn btn-ghost btn-sm btn-icon ep-back', view && 'view-back')}
            onClick={goBack}
            title={back ? 'Back' : 'Close'}
            aria-label={back ? 'Back to your environments' : 'Close'}
            data-testid={`${testId}.back`}
          >
            <ArrowLeft className="icon" aria-hidden="true" />
          </button>
        )
      }
      titles={<h2 data-testid={`${testId}.title`}>{back ? 'Managed environments' : 'Environment'}</h2>}
      onClose={modal && !view ? onClose : undefined}
      opener={opener}
      testId={testId}
    >
      <div ref={frame} className="ep-main">
        <label className="find">
          <Search className="icon" aria-hidden="true" />
          <input
            ref={field}
            type="text"
            placeholder="Find an environment"
            aria-label="Find an environment"
            autoComplete="off"
            spellCheck={false}
            value={text}
            onChange={(event) => {
              setText(event.target.value);
              setChosen(null);
            }}
            onKeyDown={onKeyDown}
            data-testid={`${testId}.find`}
          />
        </label>
        <div ref={list} className="ep-list" role="listbox" aria-label="Environments" data-testid={`${testId}.list`}>
          {pilotShown && (
            <button
              type="button"
              className={cn('ep-row ep-pilot', highlight === 'pilot' && 'hl')}
              role="option"
              aria-selected={highlight === 'pilot'}
              onClick={() => act('pilot')}
              data-testid={`${testId}.pilot`}
            >
              <PilotIcon />
              <span className="ep-name">{PILOT_LABEL}</span>
            </button>
          )}
          {yours.map(row)}
          {finding && theirs.length > 0 && (
            <div className="ep-head" data-testid={`${testId}.managed-head`}>
              Managed environments
            </div>
          )}
          {theirs.map(row)}
          {finding && !pilotShown && yours.length === 0 && theirs.length === 0 && (
            <div className="ep-none" data-testid={`${testId}.none`}>
              No environment matches “{text.trim()}”
            </div>
          )}
        </div>
        {through && (
          <button
            type="button"
            className={cn('ep-row ep-through', highlight === 'through' && 'hl')}
            onClick={() => act('through')}
            data-testid={`${testId}.managed`}
          >
            <FolderCog className="icon" aria-hidden="true" />
            <span className="ep-name">Managed environments</span>
            <span className="ep-count" data-testid={`${testId}.managed.count`}>
              {managed.length}
            </span>
            <ChevronRight className="icon" aria-hidden="true" />
          </button>
        )}
      </div>
    </PopSheet>
  );
}
