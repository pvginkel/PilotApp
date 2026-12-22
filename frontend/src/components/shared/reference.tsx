/**
 * A link of Pilot's own in text, a reference (F186): drawn as the thing's name, in the link colour,
 * underlined under the mouse, where its words are the link itself, an id alone or the thing's own
 * path, any other words kept (F186.6); the thing's icon before them, never parted from their first
 * word nor from a mark written against the link's start (F186.3). The name is cut by the app at 80
 * characters, never by the browser. Another project's thing is drawn the same way. A link to what is
 * gone, or to nothing, is a broken link: in the destructive red, `Link2Off` in the icon's place, a
 * gone thing by its name, a link to nothing by its words (F186.5); an address of the app's that
 * names no thing, a session's log, its debrief or a conversation, stays as written, as a link does
 * until it is read. A press goes to the thing in the page, through the landing every way in takes,
 * which flashes it, or says that it is gone (F185.6), again at each press (`use-reached.ts`): on
 * the desktop in the entry's place where it stays in the project shown (F97), else in an entry of
 * its own. A press with a key held or the
 * middle button is the browser's own, the link the thing's full one. Inside a link or a button,
 * where a link cannot nest, it is a span that goes there on a click or on Enter; where a ticket id
 * is plain text there, a project's tab and a steps button's name, it is the name alone (→ D182).
 * Named, off a phone, under the mouse or with the keyboard's focus, it has its popover (F186.4),
 * which an Esc hides before what lies under it, the link keeping the focus, till the link is hovered
 * or focused anew (F110); on a phone a tap goes straight to the thing (F98.8).
 */

import { useCallback, useContext, useEffect, useId, useLayoutEffect, useRef, useState, type FocusEvent, type PointerEvent, type ReactNode, type SyntheticEvent } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate, useRouter } from '@tanstack/react-router';
import { Link2Off } from 'lucide-react';
import { ProjectIcon, ThingIcon } from '@/components/shared/thing-icon';
import { TabMovesContext } from '@/hooks/use-doc-tabs';
import { usePermalink, type Thing } from '@/hooks/use-permalink';
import { isPhone } from '@/hooks/use-phone';
import { ShownProjectContext } from '@/hooks/use-project-address';
import { pressed } from '@/hooks/use-reached';
import { sizeOf } from '@/lib/file-size';
import { useEscape } from '@/lib/keys';
import { cutName, folderOf, NAME, pathOf, wordsAreLink } from '@/lib/permalinks';
import { cssPx } from '@/lib/zoom';

/** How the popover shown hides, one at a time: the link under the mouse takes it from the one with the focus. */
let popped: (() => void) | null = null;

/** The routes whose address names a thing of the record's: the project, and each thing's link and address by id (F185.1). */
const THINGS = new Set([
  '/_shell/projects/$address',
  '/_shell/projects/$address/items/$itemId',
  '/_shell/projects/$address/inbox/$itemId',
  '/_shell/projects/$address/items/$itemId/blocks/$blockId',
  '/_shell/projects/$address/inbox/$itemId/blocks/$blockId',
  '/_shell/projects/$address/items/$itemId/attachments/$attachmentId',
  '/_shell/projects/$address/documents/$documentId',
  '/_shell/projects/$address/documents/$documentId/clarification',
  '/_shell/projects/$address/documents/$documentId/attachments/$attachmentId',
  '/_shell/projects/$address/attachments/$',
  '/_shell/projects/$address/project',
  '/_shell/projects/$address/project-document',
  '/_shell/projects/$address/project/blocks/$blockId',
  '/_shell/projects/$address/handbook',
  '/_shell/projects/$address/journal',
  '/_shell/projects/$address/plan/$taskId',
  '/_shell/projects/$address/plan/notes/$noteId',
]);

/** Whether `href` is a thing's address, or none of the app's: what a link that names nothing is broken at. */
function thingOrNothingAt(router: ReturnType<typeof useRouter>, href: string): boolean {
  const [, params, route] = router.getMatchedRoutes(new URL(href).pathname);
  // A path no route takes whole is matched loosely, the rest of it under `**`.
  return route === undefined || '**' in params || THINGS.has(route.id);
}

/** Where a reference stands: in text, inside a link or a button, or where a ticket id is plain text. */
type ReferenceAs = 'link' | 'nested' | 'plain';

interface ReferenceProps {
  /** The link as written, a link of Pilot's own (`isOwn`). */
  href: string;
  /** Its words as plain text. */
  words: string;
  /** Its words as drawn, while it is drawn as written; its plain words where unset. */
  children?: ReactNode;
  as?: ReferenceAs;
}

export function Reference({ href, words, children = words, as = 'link' }: ReferenceProps) {
  const read = usePermalink(href);
  const router = useRouter();
  const shown = useContext(ShownProjectContext);
  const tabMoves = useContext(TabMovesContext);
  const navigate = useNavigate();
  const popId = useId();
  const [under, setUnder] = useState<HTMLElement | null>(null);
  const unpop = useCallback(() => setUnder(null), []);
  const thing = read?.thing ?? null;
  const named = thing !== null && !thing.gone ? thing : null;
  const broken = read !== undefined && (thing === null ? thingOrNothingAt(router, href) : thing.gone);
  const name = thing !== null && wordsAreLink(words, href, thing) ? cutName(thing.name, NAME) : null;
  useEscape('reference', under !== null && named !== null, unpop);
  if (as === 'plain') return <>{name ?? children}</>;
  let drawn = children;
  if (named !== null || broken) {
    drawn = (
      <>
        <span className="ref-lead">
          {named !== null ? <ThingIcon thing={named} className="ref-icon" /> : <Link2Off className="ref-icon" aria-hidden="true" />}
        </span>
        {name ?? words}
      </>
    );
  }
  const drawnAs = named !== null ? 'ref' : broken ? 'ref broken' : undefined;

  const link = named?.link ?? href;
  const within = shown !== null && (read?.project != null ? read.project.id === shown.id : folderOf(href) === shown.address);
  const go = (event: SyntheticEvent) => {
    event.preventDefault();
    unpop();
    void navigate({ href: pathOf(link), replace: tabMoves && within, state: pressed() });
  };
  const popUnder = (element: HTMLElement) => {
    if (named === null || isPhone()) return;
    if (popped !== unpop) popped?.();
    popped = unpop;
    setUnder(element);
  };
  const marks = {
    'data-testid': 'reference',
    'data-ref': href,
    'data-named': named !== null,
    'data-broken': broken,
    onPointerEnter: (event: PointerEvent<HTMLElement>) => popUnder(event.currentTarget),
    onPointerLeave: unpop,
    onFocus: (event: FocusEvent<HTMLElement>) => {
      if (event.currentTarget.matches(':focus-visible')) popUnder(event.currentTarget);
    },
    onBlur: unpop,
    'aria-describedby': under !== null && named !== null ? popId : undefined,
  };
  const pop = under !== null && named !== null && (
    <ReferencePop id={popId} under={under} thing={named} project={read!.project!.id === shown?.id ? null : (read!.project!.name ?? 'New project')} onGone={unpop} />
  );
  if (as === 'nested') {
    const press = (event: SyntheticEvent) => {
      // The link or the button around it must not act too: the click bubbles to it, and so does
      // Enter, which a link turns into a click of its own.
      event.stopPropagation();
      go(event);
    };
    return (
      <>
        <span
          className={drawnAs ?? 'mention'}
          role="link"
          tabIndex={0}
          onClick={press}
          onKeyDown={(event) => event.key === 'Enter' && press(event)}
          {...marks}
        >
          {drawn}
        </span>
        {pop}
      </>
    );
  }
  return (
    <>
      <a
        href={link}
        className={drawnAs}
        onClick={(event) => {
          if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
          go(event);
        }}
        {...marks}
      >
        {drawn}
      </a>
      {pop}
    </>
  );
}

/** The popover's distance from its link, and the least it keeps from the window's edge, in pixels. */
const GAP = 6;
const EDGE = 8;

interface ReferencePopProps {
  id: string;
  /** The link it stands under. */
  under: HTMLElement;
  thing: Thing;
  /** The name of the thing's project where it is another than the one shown. */
  project: string | null;
  /** Called once the page scrolls under it, which leaves it standing apart from its link. */
  onGone: () => void;
}

/**
 * A reference's popover (F186.4), in the page's body over every pane: under the link, its left edge
 * at the left of the link's longest line, its only one where it does not wrap, kept inside the
 * window, over the link where the room under it is short; the thing's icon, then its title, three
 * lines at most, flowing under the icon; under them its first words, an attachment with none its
 * type and size; another project's thing that project's name over them. The pointer passes through
 * it, so that it never holds its link's hover.
 */
function ReferencePop({ id, under, thing, project, onGone }: ReferencePopProps) {
  const pop = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => place(pop.current!, under), [under]);
  useEffect(() => {
    window.addEventListener('scroll', onGone, true);
    return () => window.removeEventListener('scroll', onGone, true);
  }, [onGone]);
  const words = thing.excerpt ?? (thing.attachment !== null ? `${thing.attachment.content_type.split(';')[0]!.trim()} · ${sizeOf(thing.attachment.size)}` : null);
  return createPortal(
    <div ref={pop} id={id} className="ref-pop" role="tooltip" data-testid="reference.popover">
      {project !== null && (
        <div className="rp-project" data-testid="reference.popover.project">
          <ProjectIcon className="icon" aria-hidden="true" />
          <span>{project}</span>
        </div>
      )}
      <div className="rp-title" data-testid="reference.popover.title">
        <ThingIcon thing={thing} className="icon" />
        <b>{thing.title}</b>
      </div>
      {words !== null && (
        <div className="rp-text" data-testid="reference.popover.text">
          {words}
        </div>
      )}
    </div>,
    document.body,
  );
}

function place(pop: HTMLElement, under: HTMLElement): void {
  const lines = linesOf(under);
  const first = lines[0]!;
  const last = lines[lines.length - 1]!;
  const longest = lines.reduce((widest, line) => (line.width > widest.width ? line : widest));
  // The link and the window measured in the window's pixels, placed in the page's.
  const [width, height] = [cssPx(window.innerWidth), cssPx(window.innerHeight)];
  const left = Math.max(EDGE, Math.min(width - pop.offsetWidth - EDGE, cssPx(longest.left)));
  const below = cssPx(last.bottom) + GAP + pop.offsetHeight <= height - EDGE;
  pop.style.left = `${left}px`;
  pop.style.top = `${below ? cssPx(last.bottom) + GAP : cssPx(first.top) - GAP - pop.offsetHeight}px`;
}

/** The link's lines in the window, top to bottom: its rects joined where they share a line, which a browser may give several. */
function linesOf(under: HTMLElement): DOMRect[] {
  const lines: DOMRect[] = [];
  for (const rect of under.getClientRects()) {
    const middle = (rect.top + rect.bottom) / 2;
    const line = lines.find((each) => each.top <= middle && middle <= each.bottom);
    if (line === undefined) {
      lines.push(DOMRect.fromRect(rect));
      continue;
    }
    const left = Math.min(line.left, rect.left);
    const right = Math.max(line.right, rect.right);
    const top = Math.min(line.top, rect.top);
    const bottom = Math.max(line.bottom, rect.bottom);
    line.x = left;
    line.y = top;
    line.width = right - left;
    line.height = bottom - top;
  }
  return lines;
}
