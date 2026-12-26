/**
 * The Environments popup (F177): KubeCoder's VS Code environment list in Pilot, for upkeep alone,
 * in parity with it (D300). In the session log's frame (`pop-sheet.tsx`, F177.1), over the screen
 * that opens it: on the side's tint, 90 % of the screen's width up to 640 px, up to 560 px tall,
 * centred both ways; its cross, Esc, a press outside it and a press on what opened it closing it,
 * and its opener closing it as the screen goes out of sight or the window crosses a phone's width.
 * It opens on the default list every time.
 *
 * Its head (F177.2): "Environments" and the list's dimmed description (`env-list.ts`); then the
 * eye, "Show hidden environments", or on the hidden list the arrow, "Back", one button that keeps
 * the focus as it swaps; +, "Create Environment", pressed while Create shows in the list's place
 * (`env-create.tsx`, F177.10), a press again going back to the list; ?, "Open Help", KubeCoder's
 * manual in a new tab; the cross. Under it one of the two lists (F177.3), live (`use-fleet.ts`,
 * F177.12), in KubeCoder's order: an empty default list KubeCoder's "No environments are
 * running.", with the link to the hidden list where that holds any; an empty hidden list nothing;
 * neither before Pilot has read the fleet once. Create goes back to the list it left by its arrow,
 * Esc or the + pressed again, and to the other list by the eye or Back; an environment created
 * shows the default list, the new environment scrolled into view as KubeCoder reports it. Where
 * Create had the focus as it went, the popup takes it.
 *
 * A row (F177.4): one line, 28 px, the state's icon (`env-icons.tsx`), the name, or the id in mono,
 * and at its end a managed one's "M", "Managed by <client>" its tooltip, a row with none keeping no
 * room for it, then its buttons and its ⋯ (`env-acts.tsx`, F177.6), shown while the row is under
 * the pointer, one of them has the keyboard's focus, its menu is open or a question stands on one,
 * and always on a touch screen; hidden, they take no room, so that the "M" stands at the row's end.
 * No row is selected: a row never takes the focus, a click on it does nothing, and it is tinted
 * under the pointer and while its menu is open. Its tooltip is KubeCoder's hover (`env-row.ts`,
 * F177.5). A Start waiting on KubeCoder's answer turns a stopped row's icon to the loader
 * (`use-env-starts.ts`); a Start of one of yours on the hidden list takes the view back to the
 * default list once KubeCoder accepts it, a managed one's leaving it there, and Create, where it
 * shows, standing over it as it was.
 *
 * A row's menu (`env-menu.tsx`, F177.7), one open at a time, while its row shows with a verb to
 * offer: behind the ⋯, which opens its row's in place of another row's and closes its own; on a
 * right-click on the row at the pointer; on Shift+F10 or the menu key on one of the row's buttons.
 * Its Rename puts the name's field in the row in the name's place (`env-rename.tsx`, F177.11), the
 * row's buttons and ⋯ gone and its menu not offered while it stands, one row at a time; the field
 * goes as its row leaves the list.
 *
 * On a phone it is a screen of its own over the home's tabs (F98.4): the whole screen with no edge,
 * shadow or cross, its head a view's, the arrow back at its left closing it, as Esc does; its opener
 * keeps it in the browser's history, which Back takes off. A row there is 40 px, has no tooltip and
 * no ⋯, and shows its buttons always; a tap on it off its buttons opens its menu, on another row
 * that row's in its place, and on the same row closes it.
 *
 * `EnvPopup` reads the fleet and holds what its rows read and write, and `EnvSheet` draws the popup
 * of them.
 */

import { useCallback, useLayoutEffect, useRef, useState, type ComponentType, type SyntheticEvent } from 'react';
import { ArrowLeft, CircleHelp, Eye, Plus } from 'lucide-react';
import { RowActs } from '@/components/environments/env-acts';
import { Create, type CreateProps } from '@/components/environments/env-create';
import { EnvStateIcon } from '@/components/environments/env-icons';
import { RowMenu, type MenuAt } from '@/components/environments/env-menu';
import { RenameField } from '@/components/environments/env-rename';
import { focusLost, PopSheet } from '@/components/shared/pop-sheet';
import { useEnvActs, type EnvActs } from '@/hooks/use-env-acts';
import { useEnvStarts, type EnvStarts, type StartVerb } from '@/hooks/use-env-starts';
import { useFleet } from '@/hooks/use-fleet';
import { usePhone } from '@/hooks/use-phone';
import { CONTEXT_MENU } from '@/lib/env-actions';
import { environmentList } from '@/lib/env-list';
import { environmentTooltip } from '@/lib/env-row';
import { labelOf, named, type Fleet, type FleetEnvironment } from '@/lib/fleet';
import { useEscape } from '@/lib/keys';
import { cn } from '@/lib/utils';
import { cssPx } from '@/lib/zoom';
import './environments.css';

/** KubeCoder's manual. */
const HELP = 'https://kubecoder.home/help/';

/** The row's menu that is open, and where it opened. */
interface OpenMenu {
  envId: string;
  at: MenuAt;
}

interface EnvPopupProps {
  /** Its cross, Esc and a press outside it; on a phone its arrow back and Esc. */
  onClose: () => void;
  /** What opened it, pressed again: its click closes it. */
  opener: (target: Element) => boolean;
  testId: string;
}

export function EnvPopup({ onClose, opener, testId }: EnvPopupProps) {
  const fleet = useFleet();
  const starts = useEnvStarts();
  const acts = useEnvActs();
  return <EnvSheet fleet={fleet} starts={starts} acts={acts} create={Create} onClose={onClose} opener={opener} testId={testId} />;
}

interface EnvSheetProps extends EnvPopupProps {
  /** The fleet as read; undefined until its first read lands. */
  fleet: Fleet | undefined;
  /** The starts under way, and a row's Start and Retry. */
  starts: EnvStarts;
  /** What the rows read and write. */
  acts: EnvActs;
  /** Create's view, drawn in the list's place while the head's + is pressed. */
  create: ComponentType<CreateProps>;
}

export function EnvSheet({ fleet, starts, acts, create: CreateSlot, onClose, opener, testId }: EnvSheetProps) {
  const phone = usePhone();
  const [hiddenShown, setHiddenShown] = useState(false);
  const [creating, setCreating] = useState(false);
  const body = useRef<HTMLDivElement>(null);
  // An environment created, scrolled into view once its row is listed.
  const reveal = useRef<string | null>(null);
  // The list shown, for a start that lands later, false once the popup has gone.
  const onHidden = useRef(false);
  useLayoutEffect(() => {
    onHidden.current = hiddenShown;
    return () => {
      onHidden.current = false;
    };
  }, [hiddenShown]);
  const { rows, description, anyHidden } = environmentList(fleet?.environments ?? [], hiddenShown);
  useEscape('overlay', phone, onClose);
  const toList = () => setCreating(false);
  useEscape('overlay', creating, toList);
  const [menu, setMenu] = useState<OpenMenu | null>(null);
  const closeMenu = useCallback(() => setMenu(null), []);
  // A menu goes as its row leaves the list or its state offers nothing there.
  const menuRow = menu === null ? undefined : rows.find((environment) => environment.env_id === menu.envId);
  if (menu !== null && (menuRow === undefined || CONTEXT_MENU[menuRow.status].length === 0)) setMenu(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  if (renaming !== null && !rows.some((environment) => environment.env_id === renaming)) setRenaming(null);
  const popupOf = useCallback(() => body.current?.closest<HTMLElement>('.envpop') ?? null, []);

  const wasCreating = useRef(false);
  useLayoutEffect(() => {
    if (wasCreating.current && !creating && focusLost()) popupOf()?.focus({ preventScroll: true });
    wasCreating.current = creating;
  }, [creating, popupOf]);
  useLayoutEffect(() => {
    if (reveal.current === null || creating) return;
    const row = body.current!.querySelector(`[data-env-id="${CSS.escape(reveal.current)}"]`);
    if (row === null) return;
    reveal.current = null;
    row.scrollIntoView({ block: 'nearest' });
  });

  const showList = (toHidden: boolean) => {
    setHiddenShown(toHidden);
    body.current!.scrollTop = 0;
  };
  const swap = (toHidden: boolean) => {
    showList(toHidden);
    setCreating(false);
  };
  const created = (envId: string) => {
    reveal.current = envId;
    setHiddenShown(false);
    setCreating(false);
  };
  // KubeCoder's `startLeavesHiddenList()`: a start moves one of yours off the hidden list, and
  // flips the list alone, Create's view standing where it shows.
  const start = (environment: FleetEnvironment, verb: StartVerb) =>
    starts.start(environment, verb, () => {
      if (onHidden.current && environment.managed_by === null) showList(false);
    });

  return (
    <PopSheet
      className={cn('envpop', phone && 'phone')}
      back={
        phone && (
          <button
            type="button"
            className="btn btn-ghost btn-icon ek-exit"
            onClick={onClose}
            title="Close"
            aria-label="Close"
            data-testid={`${testId}.exit`}
          >
            <ArrowLeft className="icon" aria-hidden="true" />
          </button>
        )
      }
      titles={
        <>
          <h2 data-testid={`${testId}.title`}>Environments</h2>
          {description !== null && (
            <span className="ek-desc" data-testid={`${testId}.description`}>
              {description}
            </span>
          )}
        </>
      }
      acts={
        <>
          <button
            type="button"
            className="btn btn-ghost btn-sm btn-icon"
            onClick={() => swap(!hiddenShown)}
            title={hiddenShown ? 'Back' : 'Show hidden environments'}
            aria-label={hiddenShown ? 'Back' : 'Show hidden environments'}
            data-testid={`${testId}.swap`}
          >
            {hiddenShown ? <ArrowLeft className="icon" aria-hidden="true" /> : <Eye className="icon" aria-hidden="true" />}
          </button>
          <button
            type="button"
            className={cn('btn btn-ghost btn-sm btn-icon', creating && 'on')}
            onClick={() => setCreating(!creating)}
            title="Create Environment"
            aria-label="Create Environment"
            aria-pressed={creating}
            data-testid={`${testId}.plus`}
          >
            <Plus className="icon" aria-hidden="true" />
          </button>
          <a
            className="btn btn-ghost btn-sm btn-icon"
            href={HELP}
            target="_blank"
            rel="noreferrer"
            title="Open Help"
            aria-label="Open Help"
            data-testid={`${testId}.help`}
          >
            <CircleHelp className="icon" aria-hidden="true" />
          </a>
        </>
      }
      onClose={phone ? undefined : onClose}
      opener={opener}
      testId={testId}
    >
      <div ref={body} className="ek-body" hidden={creating} data-testid={`${testId}.body`}>
        {rows.length > 0 ? (
          <div role="list" aria-label="Environments" data-testid={`${testId}.list`}>
            {rows.map((environment) => (
              <Row
                key={environment.env_id}
                environment={environment}
                acts={acts}
                phone={phone}
                starting={starts.starting(environment.env_id)}
                onStart={start}
                menu={menu?.envId === environment.env_id ? menu.at : null}
                onMenu={(at) => setMenu({ envId: environment.env_id, at })}
                onToggleMenu={(anchor) => setMenu(menu?.envId === environment.env_id ? null : { envId: environment.env_id, at: { anchor } })}
                onCloseMenu={closeMenu}
                renaming={renaming === environment.env_id}
                onRename={() => setRenaming(environment.env_id)}
                onRenameEnd={() => setRenaming(null)}
                popupOf={popupOf}
                testId={testId}
              />
            ))}
          </div>
        ) : (
          fleet?.read === true &&
          !hiddenShown && (
            <div className="ek-empty" data-testid={`${testId}.empty`}>
              <p>No environments are running.</p>
              {anyHidden && (
                <button type="button" className="ek-link" onClick={() => swap(true)} data-testid={`${testId}.empty.link`}>
                  Show stopped and managed environments
                </button>
              )}
            </div>
          )
        )}
      </div>
      {creating && <CreateSlot onBack={toList} onCreated={created} testId={testId} />}
    </PopSheet>
  );
}

interface RowProps {
  environment: FleetEnvironment;
  /** What its buttons, its menu and its name's field read and write. */
  acts: EnvActs;
  phone: boolean;
  starting: boolean;
  onStart: (environment: FleetEnvironment, verb: StartVerb) => void;
  /** Where its menu opened, while it is open. */
  menu: MenuAt | null;
  /** Opens its menu, in place of another row's. */
  onMenu: (at: MenuAt) => void;
  /** Its ⋯'s press and a phone's tap: opens its menu, or closes it where it is open. */
  onToggleMenu: (anchor: HTMLElement) => void;
  onCloseMenu: () => void;
  /** Its name's field stands in its name's place. */
  renaming: boolean;
  /** Its menu's Rename: the name's field in its row. */
  onRename: () => void;
  onRenameEnd: () => void;
  /** The popup, where the focus goes as the menu closes where what had it is gone, and as the name's field goes by a key. */
  popupOf: () => HTMLElement | null;
  testId: string;
}

/** An event on the row itself: what its menu and its questions hold stands in the page's body. */
const onRow = (event: SyntheticEvent) => event.currentTarget.contains(event.target as Node);

/** Where a menu the keyboard opens stands: under the row, from its left. */
const keyed = (row: Element): MenuAt => {
  const box = row.getBoundingClientRect();
  return { x: cssPx(box.left) + 40, y: cssPx(box.bottom) };
};

export function Row({
  environment,
  acts,
  phone,
  starting,
  onStart,
  menu,
  onMenu,
  onToggleMenu,
  onCloseMenu,
  renaming,
  onRename,
  onRenameEnd,
  popupOf,
  testId,
}: RowProps) {
  const offered = CONTEXT_MENU[environment.status].length > 0 && !renaming;
  const self = useRef<HTMLDivElement>(null);
  // The name's field gone by a key: the focus goes to the row's ⋯, else the popup.
  const refocus = useRef(false);
  useLayoutEffect(() => {
    if (!refocus.current || renaming) return;
    refocus.current = false;
    (self.current!.querySelector<HTMLElement>('.ek-more') ?? popupOf())?.focus({ preventScroll: true });
  });
  return (
    <div
      ref={self}
      className={cn('ek-row', menu !== null && 'menu-on', renaming && 'renaming')}
      role="listitem"
      title={phone ? undefined : environmentTooltip(environment)}
      onClick={(event) => {
        if (!phone || !offered || !onRow(event) || (event.target as Element).closest('button, a, input') !== null) return;
        onToggleMenu(event.currentTarget);
      }}
      onContextMenu={(event) => {
        // The name's field keeps the browser's own menu.
        if (!onRow(event) || (event.target as Element).closest('input') !== null) return;
        event.preventDefault();
        // A menu key's comes as the main button's.
        if (offered) onMenu(event.button === 2 ? { x: cssPx(event.clientX), y: cssPx(event.clientY) } : keyed(event.currentTarget));
      }}
      onKeyDown={(event) => {
        if (!onRow(event) || !(event.key === 'ContextMenu' || (event.key === 'F10' && event.shiftKey))) return;
        if ((event.target as Element).closest('button') === null) return;
        event.preventDefault();
        if (offered) onMenu(keyed(event.currentTarget));
      }}
      data-env-id={environment.env_id}
      data-testid={`${testId}.env`}
    >
      <EnvStateIcon environment={environment} starting={starting} />
      {renaming ? (
        <RenameField
          environment={environment}
          acts={acts}
          onEnd={(keyed) => {
            refocus.current = keyed;
            onRenameEnd();
          }}
          testId={`${testId}.env`}
        />
      ) : (
        <span className={cn('ek-name', !named(environment) && 'mono')} data-testid={`${testId}.env.name`}>
          {labelOf(environment)}
        </span>
      )}
      <span className="ek-end">
        {environment.managed_by !== null && (
          <span className="ek-badge" title={`Managed by ${environment.managed_by}`} data-testid={`${testId}.env.badge`}>
            M
          </span>
        )}
        {!renaming && (
          <RowActs
            environment={environment}
            acts={acts}
            starting={starting}
            onStart={onStart}
            more={phone || !offered ? null : { open: menu !== null, onToggle: onToggleMenu }}
            testId={`${testId}.env`}
          />
        )}
      </span>
      {menu !== null && (
        <RowMenu
          environment={environment}
          acts={acts}
          at={menu}
          phone={phone}
          onClose={onCloseMenu}
          onRename={onRename}
          fallback={popupOf}
          testId={`${testId}.env`}
        />
      )}
    </div>
  );
}
