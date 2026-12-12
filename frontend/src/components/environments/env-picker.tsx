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
 * A pick of an environment opens the folder screen in the same frame, KubeCoder's launch-folder pick
 * (F176.6, F176.7; `use-folder-pick.ts`): Pilot's start for a person, whether it runs or not, then
 * its folders read. Its head the arrow back and the environment's name, or its id in mono, the id
 * the title's tooltip; KubeCoder's line, "Pick the folder to launch in", over two skeleton rows,
 * production's Skeleton, pulsing under reduced motion too, until the start and the read answer;
 * then each folder by the cwd rule in mono, its full path the tooltip, a press picking the
 * environment with it; one folder taken at once. A failed start or read is one line, "Failed:
 * <reason>", with no Retry (F176.8); one stopped meanwhile takes the screen back to the list. ↓, ↑
 * and Enter work over the folders, the first highlighted once they show where Enter picked the
 * environment; Esc and the arrow go back to the list, which stands as it was left.
 *
 * On a phone the modal is a view of its own (F176.12): the whole screen with no edge, shadow or
 * cross, its head a view's, the arrow back at its left going back a level and on your environments
 * closing it, as Esc does; its opener keeps it in the browser's history, which Back takes off.
 */

import { useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react';
import { ArrowLeft, ChevronRight, Folder, FolderCog, Search, TriangleAlert } from 'lucide-react';
import { EnvGlyph } from '@/components/environments/env-glyph';
import { PilotIcon } from '@/components/shared/pilot-icon';
import { focusLost, PopSheet } from '@/components/shared/pop-sheet';
import { Skeleton } from '@/components/ui/skeleton';
import { useFleet } from '@/hooks/use-fleet';
import { useFolderPick } from '@/hooks/use-folder-pick';
import { usePhone } from '@/hooks/use-phone';
import { useEscape } from '@/lib/keys';
import { cwdLabel, labelOf, matches, named, splitFleet, type FleetEnvironment } from '@/lib/fleet';
import { cn } from '@/lib/utils';
import './environments.css';

/**
 * What a pick yields to what opened the picker (F176.9): a Pilot chat, from the Pilot row; or an
 * environment and a folder, an absolute path. A pick makes nothing.
 */
export type Pick = { pilot: true } | { env: FleetEnvironment; folder: string };

/** The skeleton rows' bars, each a share of its row (F176.7). */
const SKELETON_BARS = ['55%', '40%'];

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
  const folderList = useRef<HTMLDivElement>(null);
  // The highlight moved by a key, which scrolls it into view.
  const moved = useRef(false);
  const folderPick = useFolderPick((env, folder) => onPick({ env, folder }));
  const { asked, screen } = folderPick;
  const onFolders = asked !== null;
  const wasOnFolders = useRef(false);
  const [folderChosen, setFolderChosen] = useState<number | null>(null);
  // The environment the folder screen is for, as the fleet names it now.
  const folderEnv = asked === null ? null : (fleet?.environments.find((environment) => environment.env_id === asked.env.env_id) ?? asked.env);
  const folders = screen.phase === 'folders' ? screen.folders : [];
  const folderHighlight = folders.length === 0 ? null : (folderChosen ?? (asked?.keyboard ? 0 : null));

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
  const level = onFolders ? 'folders' : back ? 'managed' : 'list';

  useLayoutEffect(() => {
    if (modal) field.current!.focus({ preventScroll: true });
  }, [modal]);
  useLayoutEffect(() => {
    if (!moved.current) return;
    moved.current = false;
    (onFolders ? folderList.current! : frame.current!).querySelector('.ep-row.hl')?.scrollIntoView({ block: 'nearest' });
  }, [highlight, folderHighlight, onFolders]);
  // The folder screen takes the focus as it opens; the list gives it to the field again where the
  // screen had it.
  useLayoutEffect(() => {
    if (onFolders) folderList.current!.focus({ preventScroll: true });
    else if (wasOnFolders.current && (modal || focusLost())) field.current!.focus({ preventScroll: true });
    wasOnFolders.current = onFolders;
  }, [onFolders, asked, modal]);
  useEscape('overlay', view, () => onClose!());

  const switchTo = (toManaged: boolean) => {
    setManagedView(toManaged);
    setChosen(null);
    list.current!.scrollTop = 0;
    // The mockup's `switchTo()`: the field takes the focus wherever it was inside the picker, its
    // head's arrow included, which goes as the managed ones do.
    const picker = frame.current!.closest('.env-picker');
    if (modal || picker?.contains(document.activeElement)) field.current!.focus({ preventScroll: true });
  };
  const goBack = () => {
    if (onFolders) folderPick.back();
    else if (back) switchTo(false);
    else onClose!();
  };
  const act = (key: RowKey, keyboard = false) => {
    if (key === 'through') switchTo(true);
    else if (key === 'pilot') onPick({ pilot: true });
    else {
      const environment = [...yours, ...theirs].find((each) => `e:${each.env_id}` === key)!;
      setFolderChosen(null);
      folderPick.open(environment, keyboard);
    }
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
      if (highlight !== null) act(highlight, true);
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

  const onFolderKey = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (folders.length === 0) return;
      const at = folderHighlight ?? -1;
      moved.current = true;
      setFolderChosen(event.key === 'ArrowDown' ? (at < 0 ? 0 : Math.min(folders.length - 1, at + 1)) : at <= 0 ? 0 : at - 1);
    } else if (event.key === 'Enter' && event.target === event.currentTarget) {
      event.preventDefault();
      if (folderHighlight !== null) onPick({ env: folderEnv!, folder: folders[folderHighlight] });
    } else if (event.key === 'Escape') {
      // The folder screen's own: the modal's Esc closes it from the list alone.
      event.preventDefault();
      event.stopPropagation();
      folderPick.back();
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
        onClick={() => act(key)}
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
        (level !== 'list' || view) && (
          <button
            type="button"
            className={cn('btn btn-ghost btn-sm btn-icon ep-back', view && 'view-back')}
            onClick={goBack}
            title={level === 'list' ? 'Close' : 'Back'}
            aria-label={level === 'folders' ? 'Back to the environments' : level === 'managed' ? 'Back to your environments' : 'Close'}
            data-testid={`${testId}.back`}
          >
            <ArrowLeft className="icon" aria-hidden="true" />
          </button>
        )
      }
      titles={
        folderEnv !== null ? (
          <h2 className={cn(!named(folderEnv) && 'mono')} title={folderEnv.env_id} data-testid={`${testId}.title`}>
            {labelOf(folderEnv)}
          </h2>
        ) : (
          <h2 data-testid={`${testId}.title`}>{back ? 'Managed environments' : 'Environment'}</h2>
        )
      }
      onClose={modal && !view ? onClose : undefined}
      opener={opener}
      testId={testId}
    >
      <div ref={frame} className="ep-main" hidden={onFolders}>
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
      {onFolders && (
        <div className="ep-cwd" data-testid={`${testId}.folders`}>
          <p className="ep-cwd-line">Pick the folder to launch in</p>
          <div
            ref={folderList}
            className="ep-list"
            role="listbox"
            aria-label="Folders"
            aria-busy={screen.phase === 'loading'}
            tabIndex={-1}
            onKeyDown={onFolderKey}
            data-testid={`${testId}.folders.list`}
            data-phase={screen.phase}
          >
            {screen.phase === 'loading' &&
              SKELETON_BARS.map((bar) => (
                <div key={bar} className="ep-skel-row" data-testid={`${testId}.folders.skeleton`}>
                  <Skeleton width={16} height={16} className="ep-skel-icon" />
                  <Skeleton width={bar} height={16} />
                </div>
              ))}
            {screen.phase === 'failed' && (
              <div className="ep-failed" title={screen.detail ?? undefined} data-testid={`${testId}.folders.failed`}>
                <TriangleAlert className="icon" aria-hidden="true" />
                <span>{screen.reason === null ? 'Failed' : `Failed: ${screen.reason}`}</span>
              </div>
            )}
            {folders.map((folder, at) => (
              <button
                key={folder}
                type="button"
                className={cn('ep-row', folderHighlight === at && 'hl')}
                role="option"
                aria-selected={folderHighlight === at}
                title={folder}
                onClick={() => onPick({ env: folderEnv!, folder })}
                data-folder={folder}
                data-testid={`${testId}.folder`}
              >
                <Folder className="icon" aria-hidden="true" />
                <span className="ep-name mono">{cwdLabel(folder)}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </PopSheet>
  );
}
