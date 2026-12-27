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
 * managed ones; its pick is taken at once (F176.4). With one repository's filter, a gone
 * environment's chat's (F176.10), the lists hold that repository's environments alone, the swap
 * row's count theirs, and where it has none left, one muted line, "No environment of <owner/Name>".
 *
 * Its keys (F176.11), the field's: ↓ and ↑ move a highlight over the Pilot row, the environments and
 * the swap row; Enter picks the row highlighted, or swaps on the swap row; text typed highlights the
 * first row; Esc in the modal closes it, the focus back on what opened it, and on the page clears
 * the text, then goes back from the managed ones to yours.
 *
 * With the folder step's switch, New chat's, a pick of an environment opens the folder screen in
 * the same frame, KubeCoder's launch-folder pick (F176.6; `use-folder-pick.ts`): its folders read
 * at once, whatever its status, with no start, which New chat asks as the folder's pick opens the
 * new chat (F176.7). Its head the arrow back and the environment's name, or its id in mono, the id
 * the title's tooltip; KubeCoder's line, "Pick the folder to launch in", over two skeleton rows,
 * production's Skeleton, pulsing under reduced motion too, until the read answers; then each
 * folder by the cwd rule in mono, its full path the tooltip, a press picking the environment with
 * it; one folder taken at once. A failed read is one line, "Failed: <reason>", with no Retry
 * (F176.8). ↓, ↑ and Enter work over the folders, the first highlighted once they show where Enter
 * picked the environment; Esc and the arrow go back to the list, which stands as it was left. With
 * no folder step, a pick of an environment is taken at once, the environment alone, whether it
 * runs or not, with no start (F176.9).
 *
 * On a phone the modal is a view of its own (F176.12): the whole screen with no edge, shadow or
 * cross, its head a view's, the arrow back at its left going back a level and on your environments
 * closing it, as Esc does; its opener keeps it in the browser's history, which Back takes off.
 *
 * `EnvPicker` is the picker on the live fleet and the server's read of an environment's folders;
 * `EnvPickerSheet` draws it, on the fleet and the read it is handed.
 */

import { useLayoutEffect, useRef, useState, type KeyboardEvent, type RefObject } from 'react';
import { ArrowLeft, ChevronRight, Folder, FolderCog, TriangleAlert } from 'lucide-react';
import { EnvGlyph } from '@/components/environments/env-glyph';
import { FindField } from '@/components/shared/find-field';
import { PilotIcon } from '@/components/shared/pilot-icon';
import { focusLost, PopSheet } from '@/components/shared/pop-sheet';
import { Skeleton } from '@/components/ui/skeleton';
import { useFleet } from '@/hooks/use-fleet';
import { readFolders, useFolderPick, type FoldersRead } from '@/hooks/use-folder-pick';
import { usePhone } from '@/hooks/use-phone';
import { useEscape } from '@/lib/keys';
import { cwdLabel, labelOf, matches, named, splitFleet, type Fleet, type FleetEnvironment } from '@/lib/fleet';
import { cn } from '@/lib/utils';
import './environments.css';

/**
 * What a pick yields to what opened the picker (F176.9): a Pilot chat, from the Pilot row; or an
 * environment and a folder, an absolute path, from the folder step. A pick makes nothing.
 */
export type Pick = { pilot: true } | { env: FleetEnvironment; folder: string };

/** What a pick yields from a picker with no folder step (F176.9): the environment alone. */
export interface EnvPick {
  env: FleetEnvironment;
}

/** The skeleton rows' bars, each a share of its row (F176.7). */
const SKELETON_BARS = ['55%', '40%'];

/** The Pilot row's label, which the find field matches as it does a name. */
const PILOT_LABEL = 'Chat with Pilot';

/** The rows the keys move over: the Pilot row, an environment by its id, the swap row. */
type RowKey = 'pilot' | `e:${string}` | 'through';

type FolderPick = ReturnType<typeof useFolderPick>;

/**
 * Its switches, set where it opens (F176.13): New chat's, "Chat with Pilot" first and the folder
 * step, its pick a Pilot chat or an environment and a folder, which New chat starts; or a gone
 * environment's chat's (F176.10), the one repository's environments alone, its pick the environment
 * alone.
 */
type Switches =
  | { pilot: true; folders: true; repo?: undefined; onPick: (pick: Pick) => void }
  | { pilot: false; folders: false; repo: string; onPick: (pick: EnvPick) => void };

type EnvPickerProps = Switches & {
  /** The modal over its host, or the frame standing on its page. */
  form: 'modal' | 'page';
  /** The modal's closing: its cross, Esc, a press outside it, and on a phone its arrow on your environments. */
  onClose?: () => void;
  /** What opened the modal, pressed again: its click closes it. */
  opener?: (target: Element) => boolean;
  testId: string;
};

export function EnvPicker(props: EnvPickerProps) {
  const fleet = useFleet();
  return <EnvPickerSheet {...props} fleet={fleet} readFolders={readFolders} />;
}

type EnvPickerSheetProps = EnvPickerProps & {
  /** The fleet as it stands now; undefined until it is read, the lists then empty. */
  fleet: Fleet | undefined;
  /** Reads a picked environment's folders for the folder screen, once at each pick: the folders, or why they could not be read. */
  readFolders: (env: FleetEnvironment) => Promise<FoldersRead>;
};

/** The picker drawn: its text, its list, its highlight and its folder screen are its own, new each time it opens. */
export function EnvPickerSheet(props: EnvPickerSheetProps) {
  const { form, pilot, repo, onClose, opener, testId, fleet } = props;
  const modal = form === 'modal';
  const phone = usePhone();
  // On a phone the modal is a view: no cross and no press outside, its arrow and Esc closing it.
  const view = modal && phone;
  const [managedView, setManagedView] = useState(false);
  const [text, setText] = useState('');
  const [chosen, setChosen] = useState<RowKey | null>(null);
  const list = useRef<HTMLDivElement>(null);
  // The folder step yields an environment and a folder; a picker with none never opens it.
  const folderPick = useFolderPick(props.readFolders, (env, folder) => {
    if (props.folders) props.onPick({ env, folder });
  });
  const { asked, screen } = folderPick;
  const onFolders = asked !== null;
  const [folderChosen, setFolderChosen] = useState<number | null>(null);
  const { folderEnv, folders, folderHighlight } = foldersShown(fleet, folderPick, folderChosen);

  const { managed, none, shown, highlight } = listShown(fleet, repo, text, managedView, pilot, chosen);
  const { finding, yours, theirs } = shown;
  const back = !finding && managedView;
  const level = onFolders ? 'folders' : back ? 'managed' : 'list';

  const { field, frame, folderList, keyMoved } = usePickerFocus({ modal, onFolders, asked, highlight, folderHighlight });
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
    else if (key === 'pilot') {
      // The Pilot row stands with New chat's switches alone.
      if (props.pilot) props.onPick({ pilot: true });
    } else {
      const environment = [...yours, ...theirs].find((each) => `e:${each.env_id}` === key)!;
      if (!props.folders) props.onPick({ env: environment });
      else {
        setFolderChosen(null);
        folderPick.open(environment, keyboard);
      }
    }
  };

  // A key's highlight, which scrolls it into view.
  const highlightRow = (key: RowKey) => {
    keyMoved();
    setChosen(key);
  };
  const highlightFolder = (at: number) => {
    keyMoved();
    setFolderChosen(at);
  };

  return (
    <PopSheet
      className={cn('env-picker', modal ? 'modal' : 'page', view && 'phone')}
      back={(level !== 'list' || view) && <BackArrow level={level} view={view} onBack={goBack} testId={testId} />}
      titles={<Title env={folderEnv} back={back} testId={testId} />}
      onClose={modal && !view ? onClose : undefined}
      opener={opener}
      testId={testId}
    >
      <FindList
        testId={testId}
        hidden={onFolders}
        frame={frame}
        field={field}
        list={list}
        text={text}
        shown={shown}
        managed={managed}
        none={none}
        highlight={highlight}
        modal={modal}
        managedView={managedView}
        onText={(typed) => {
          setText(typed);
          setChosen(null);
        }}
        onHighlight={highlightRow}
        onAct={act}
        onClose={onClose}
        onYours={() => switchTo(false)}
      />
      {onFolders && (
        <FolderScreen
          testId={testId}
          screen={screen}
          folders={folders}
          highlight={folderHighlight}
          list={folderList}
          onHighlight={highlightFolder}
          onPick={(folder) => {
            if (props.folders) props.onPick({ env: folderEnv!, folder });
          }}
          onBack={folderPick.back}
        />
      )}
    </PopSheet>
  );
}

interface PickerFocus {
  modal: boolean;
  onFolders: boolean;
  /** The environment whose folders the folder screen shows. */
  asked: FolderPick['asked'];
  highlight: RowKey | null;
  folderHighlight: number | null;
}

/**
 * The picker's focus and scroll: the field takes the focus as the modal opens, a highlight a key
 * moved scrolls into view, and the folder screen takes the focus as it opens, the list giving it to
 * the field again where the screen had it. It gives the field, the list's frame and the folder
 * list, and the mark a key's highlight sets (`keyMoved`).
 */
function usePickerFocus({ modal, onFolders, asked, highlight, folderHighlight }: PickerFocus) {
  const field = useRef<HTMLInputElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const folderList = useRef<HTMLDivElement>(null);
  // The highlight moved by a key, which scrolls it into view.
  const moved = useRef(false);
  const wasOnFolders = useRef(false);

  useLayoutEffect(() => {
    if (modal) field.current!.focus({ preventScroll: true });
  }, [modal]);
  useLayoutEffect(() => {
    if (!moved.current) return;
    moved.current = false;
    (onFolders ? folderList.current! : frame.current!).querySelector('.ep-row.hl')?.scrollIntoView({ block: 'nearest' });
  }, [highlight, folderHighlight, onFolders]);
  useLayoutEffect(() => {
    if (onFolders) folderList.current!.focus({ preventScroll: true });
    else if (wasOnFolders.current && (modal || focusLost())) field.current!.focus({ preventScroll: true });
    wasOnFolders.current = onFolders;
  }, [onFolders, asked, modal]);
  const keyMoved = () => {
    moved.current = true;
  };
  return { field, frame, folderList, keyMoved };
}

/** Where the picker stands: on the folder screen, on the managed environments, or on the list of yours or of what a text finds. */
type Level = 'folders' | 'managed' | 'list';

/** The head's arrow: back a level, and on a phone's view on your environments its close. */
function BackArrow({ level, view, onBack, testId }: { level: Level; view: boolean; onBack: () => void; testId: string }) {
  return (
    <button
      type="button"
      className={cn('btn btn-ghost btn-sm btn-icon ep-back', view && 'view-back')}
      onClick={onBack}
      title={level === 'list' ? 'Close' : 'Back'}
      aria-label={level === 'folders' ? 'Back to the environments' : level === 'managed' ? 'Back to your environments' : 'Close'}
      data-testid={`${testId}.back`}
    >
      <ArrowLeft className="icon" aria-hidden="true" />
    </button>
  );
}

/** The head's title: the folder screen's environment by its name, or its id in mono, the id its tooltip; else the list's. */
function Title({ env, back, testId }: { env: FleetEnvironment | null; back: boolean; testId: string }) {
  return env !== null ? (
    <h2 className={cn(!named(env) && 'mono')} title={env.env_id} data-testid={`${testId}.title`}>
      {labelOf(env)}
    </h2>
  ) : (
    <h2 data-testid={`${testId}.title`}>{back ? 'Managed environments' : 'Environment'}</h2>
  );
}

/**
 * The folder screen's environment, as the fleet names it now, its folders, and the one highlighted:
 * the one a key chose, else the first where Enter picked the environment.
 */
function foldersShown(fleet: Fleet | undefined, { asked, screen }: FolderPick, folderChosen: number | null) {
  const folderEnv = asked === null ? null : (fleet?.environments.find((environment) => environment.env_id === asked.env.env_id) ?? asked.env);
  const folders = screen.phase === 'folders' ? screen.folders : [];
  const folderHighlight = folders.length === 0 ? null : (folderChosen ?? (asked?.keyboard ? 0 : null));
  return { folderEnv, folders, folderHighlight };
}

/**
 * The list's rows of the fleet under the one repository's filter, `repo`, and the one highlighted:
 * the one a key chose while it shows, else the first while text is typed. With them the managed
 * environments' count, and `none` the repository where its filter leaves no environment.
 */
function listShown(fleet: Fleet | undefined, repo: string | undefined, text: string, managedView: boolean, pilot: boolean, chosen: RowKey | null) {
  const { mine, managed } = splitFleet((fleet?.environments ?? []).filter((environment) => repo === undefined || environment.repo === repo));
  const none = repo !== undefined && mine.length === 0 && managed.length === 0 ? repo : null;
  const shown = shownRows(mine, managed, text, managedView, pilot, none !== null);
  const { finding, keys } = shown;
  const highlight = chosen !== null && keys.includes(chosen) ? chosen : finding ? (keys[0] ?? null) : null;
  return { managed: managed.length, none, shown, highlight };
}

/** The rows the list shows, and those the keys move over in their order. */
interface Shown {
  /** Whether text is typed, the list then finding over both lists at once. */
  finding: boolean;
  pilotShown: boolean;
  yours: FleetEnvironment[];
  theirs: FleetEnvironment[];
  /** The row that swaps your environments for the managed ones. */
  through: boolean;
  keys: RowKey[];
}

/**
 * The rows `text` finds over your environments and the managed ones, or with no text those of the
 * list shown, `managedView` the managed ones; the Pilot row with New chat's switch, `pilot`, first
 * over your environments and in a search its words match; no swap row where the one repository's
 * filter leaves none, `none`.
 */
function shownRows(mine: FleetEnvironment[], managed: FleetEnvironment[], text: string, managedView: boolean, pilot: boolean, none: boolean): Shown {
  const finding = text.trim() !== '';
  const pilotShown = pilot && (finding ? PILOT_LABEL.toLowerCase().includes(text.trim().toLowerCase()) : !managedView);
  const yours = finding ? mine.filter((environment) => matches(environment, text)) : managedView ? [] : mine;
  const theirs = finding ? managed.filter((environment) => matches(environment, text)) : managedView ? managed : [];
  const through = !finding && !managedView && !none;
  const keys: RowKey[] = [
    ...(pilotShown ? (['pilot'] as const) : []),
    ...[...yours, ...theirs].map((environment): RowKey => `e:${environment.env_id}`),
    ...(through ? (['through'] as const) : []),
  ];
  return { finding, pilotShown, yours, theirs, through, keys };
}

/** The row ↓ or ↑ highlights over `length` rows from the one at `at`, -1 for none: never past either end. */
const stepped = (key: string, at: number, length: number) => (key === 'ArrowDown' ? (at < 0 ? 0 : Math.min(length - 1, at + 1)) : at <= 0 ? 0 : at - 1);

interface FindListProps {
  testId: string;
  /** Hidden while the folder screen shows, the list standing as it was left. */
  hidden: boolean;
  frame: RefObject<HTMLDivElement | null>;
  field: RefObject<HTMLInputElement | null>;
  list: RefObject<HTMLDivElement | null>;
  text: string;
  shown: Shown;
  /** The managed environments' count, on the swap row. */
  managed: number;
  /** The one repository the filter holds where it has no environment left; else null. */
  none: string | null;
  highlight: RowKey | null;
  modal: boolean;
  /** The managed environments show in place of yours. */
  managedView: boolean;
  /** Sets the text, the highlight left to it. */
  onText: (text: string) => void;
  /** A key's highlight. */
  onHighlight: (key: RowKey) => void;
  onAct: (key: RowKey, keyboard?: boolean) => void;
  onClose?: () => void;
  /** Back from the managed ones to yours. */
  onYours: () => void;
}

/** The list's screen: the find field and its keys, the rows it shows, and the row that swaps to the managed ones. */
function FindList({ testId, hidden, frame, field, list, text, shown, managed, none, highlight, modal, managedView, onText, onHighlight, onAct, onClose, onYours }: FindListProps) {
  const { finding, pilotShown, yours, theirs, through, keys } = shown;

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (keys.length === 0) return;
      const at = highlight === null ? -1 : keys.indexOf(highlight);
      onHighlight(keys[stepped(event.key, at, keys.length)]);
    } else if (event.key === 'Enter') {
      event.preventDefault();
      if (highlight !== null) onAct(highlight, true);
    } else if (event.key === 'Escape') {
      if (modal) {
        event.preventDefault();
        onClose!();
      } else if (text !== '') {
        event.preventDefault();
        onText('');
      } else if (managedView) {
        event.preventDefault();
        onYours();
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
        onClick={() => onAct(key)}
        data-env-id={environment.env_id}
        data-testid={`${testId}.env`}
      >
        <EnvGlyph running={environment.status === 'running'} />
        <span className={cn('ep-name', !named(environment) && 'mono')}>{labelOf(environment)}</span>
      </button>
    );
  };

  return (
    <div ref={frame} className="ep-main" hidden={hidden}>
      <FindField ref={field} value={text} onChange={onText} placeholder="Find an environment" onKeyDown={onKeyDown} testId={`${testId}.find`} />
      <div ref={list} className="ep-list" role="listbox" aria-label="Environments" data-testid={`${testId}.list`}>
        {pilotShown && (
          <button
            type="button"
            className={cn('ep-row ep-pilot', highlight === 'pilot' && 'hl')}
            role="option"
            aria-selected={highlight === 'pilot'}
            onClick={() => onAct('pilot')}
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
        {none !== null ? (
          <div className="ep-none" data-testid={`${testId}.none`}>
            No environment of {none}
          </div>
        ) : (
          finding &&
          !pilotShown &&
          yours.length === 0 &&
          theirs.length === 0 && (
            <div className="ep-none" data-testid={`${testId}.none`}>
              No environment matches “{text.trim()}”
            </div>
          )
        )}
      </div>
      {through && (
        <button
          type="button"
          className={cn('ep-row ep-through', highlight === 'through' && 'hl')}
          onClick={() => onAct('through')}
          data-testid={`${testId}.managed`}
        >
          <FolderCog className="icon" aria-hidden="true" />
          <span className="ep-name">Managed environments</span>
          <span className="ep-count" data-testid={`${testId}.managed.count`}>
            {managed}
          </span>
          <ChevronRight className="icon" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

interface FolderScreenProps {
  testId: string;
  screen: FolderPick['screen'];
  folders: string[];
  highlight: number | null;
  list: RefObject<HTMLDivElement | null>;
  /** A key's highlight. */
  onHighlight: (at: number) => void;
  onPick: (folder: string) => void;
  onBack: () => void;
}

/** The folder screen and its keys: KubeCoder's line over the skeleton rows, the failure's line, or the folders. */
function FolderScreen({ testId, screen, folders, highlight, list, onHighlight, onPick, onBack }: FolderScreenProps) {
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (folders.length === 0) return;
      onHighlight(stepped(event.key, highlight ?? -1, folders.length));
    } else if (event.key === 'Enter' && event.target === event.currentTarget) {
      event.preventDefault();
      if (highlight !== null) onPick(folders[highlight]);
    } else if (event.key === 'Escape') {
      // The folder screen's own: the modal's Esc closes it from the list alone.
      event.preventDefault();
      event.stopPropagation();
      onBack();
    }
  };

  return (
    <div className="ep-cwd" data-testid={`${testId}.folders`}>
      <p className="ep-cwd-line">Pick the folder to launch in</p>
      <div
        ref={list}
        className="ep-list"
        role="listbox"
        aria-label="Folders"
        aria-busy={screen.phase === 'loading'}
        tabIndex={-1}
        onKeyDown={onKeyDown}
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
            className={cn('ep-row', highlight === at && 'hl')}
            role="option"
            aria-selected={highlight === at}
            title={folder}
            onClick={() => onPick(folder)}
            data-folder={folder}
            data-testid={`${testId}.folder`}
          >
            <Folder className="icon" aria-hidden="true" />
            <span className="ep-name mono">{cwdLabel(folder)}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
