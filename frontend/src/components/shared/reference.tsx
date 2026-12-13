/**
 * A link of Pilot's own in text, a reference (F186): drawn as the thing's name, in the link colour,
 * underlined under the mouse, where its words are the link itself or an id alone, any other words
 * kept (F186.6); in a chat message the thing's icon before them, never parted from their first word
 * (F186.3). The name is cut by the app at a count, never by the browser: 80 characters in a chat
 * message, 40 elsewhere. Another project's thing is drawn the same way. A link to what is gone or to
 * nothing stays as written, and so does one until it is read (F186.5). A press goes to the thing
 * in the page, through the landing every way in takes, which flashes it, or says that it is gone
 * (F185.6): on the desktop in the entry's place where it stays in the project shown (F97), else in
 * an entry of its own. A press with a key held or the middle button is the browser's own, the link
 * the thing's full one. Inside a link or a button, where a link cannot nest, it is a span that goes
 * there on a click or on Enter; where a ticket id is plain text there, a project's tab and a steps
 * button's name, it is the name alone (→ D182). Named, off a phone, under the mouse or with the
 * keyboard's focus, it has its popover (F186.4); on a phone a tap goes straight to the thing (F98.8).
 */

import { useCallback, useContext, useEffect, useId, useLayoutEffect, useRef, useState, type FocusEvent, type PointerEvent, type ReactNode, type SyntheticEvent } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from '@tanstack/react-router';
import { ProjectIcon, ThingIcon } from '@/components/shared/thing-icon';
import { TabMovesContext } from '@/hooks/use-doc-tabs';
import { usePermalink, type Thing } from '@/hooks/use-permalink';
import { isPhone } from '@/hooks/use-phone';
import { ShownProjectContext } from '@/hooks/use-project-address';
import { sizeOf } from '@/lib/file-size';
import { CHAT_NAME, cutName, folderOf, NAME, pathOf, wordsAreLink } from '@/lib/permalinks';

/** How the popover shown hides, one at a time: the link under the mouse takes it from the one with the focus. */
let popped: (() => void) | null = null;

/** Where a reference stands: in text, inside a link or a button, or where a ticket id is plain text. */
type ReferenceAs = 'link' | 'nested' | 'plain';

interface ReferenceProps {
  /** The link as written, a link of Pilot's own (`isOwn`). */
  href: string;
  /** Its words as plain text. */
  words: string;
  /** Its words as drawn; its plain words where unset. */
  children?: ReactNode;
  /** It stands in a chat message. */
  chat?: boolean;
  as?: ReferenceAs;
}

export function Reference({ href, words, children = words, chat = false, as = 'link' }: ReferenceProps) {
  const read = usePermalink(href);
  const shown = useContext(ShownProjectContext);
  const tabMoves = useContext(TabMovesContext);
  const navigate = useNavigate();
  const popId = useId();
  const [under, setUnder] = useState<HTMLElement | null>(null);
  const unpop = useCallback(() => setUnder(null), []);
  const thing = read?.thing;
  const named = thing !== null && thing !== undefined && !thing.gone ? thing : null;
  let drawn = children;
  if (named !== null) {
    const name = wordsAreLink(words, href) ? cutName(named.name, chat ? CHAT_NAME : NAME) : null;
    if (chat) {
      const [, first, rest] = /^(\S*)([\s\S]*)$/.exec(name ?? words)!;
      drawn = (
        <>
          <span className="ref-lead">
            <ThingIcon thing={named} className="ref-icon" />
            {first}
          </span>
          {rest}
        </>
      );
    } else if (name !== null) {
      drawn = name;
    }
  }
  if (as === 'plain') return <>{drawn}</>;

  const link = named?.link ?? href;
  const within = shown !== null && (read?.project != null ? read.project.id === shown.id : folderOf(href) === shown.address);
  const go = (event: SyntheticEvent) => {
    event.preventDefault();
    unpop();
    void navigate({ href: pathOf(link), replace: tabMoves && within });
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
          className={named !== null ? 'ref' : 'mention'}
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
        className={named !== null ? 'ref' : undefined}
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
 * at the link's first line's, kept inside the window, over the link where the room under it is
 * short; the thing's icon, then its title, three lines at most, flowing under the icon; under them
 * its first words, an attachment with none its type and size; another project's thing that
 * project's name over them. The pointer passes through it, so that it never holds its link's hover.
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
  const lines = under.getClientRects();
  const first = lines[0]!;
  const last = lines[lines.length - 1]!;
  const left = Math.max(EDGE, Math.min(window.innerWidth - pop.offsetWidth - EDGE, first.left));
  const below = last.bottom + GAP + pop.offsetHeight <= window.innerHeight - EDGE;
  pop.style.left = `${left}px`;
  pop.style.top = `${below ? last.bottom + GAP : first.top - GAP - pop.offsetHeight}px`;
}
