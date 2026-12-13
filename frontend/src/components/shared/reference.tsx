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
 * button's name, it is the name alone (→ D182).
 */

import { useContext, type ReactNode, type SyntheticEvent } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { ThingIcon } from '@/components/shared/thing-icon';
import { TabMovesContext } from '@/hooks/use-doc-tabs';
import { usePermalink } from '@/hooks/use-permalink';
import { ShownProjectContext } from '@/hooks/use-project-address';
import { CHAT_NAME, cutName, folderOf, NAME, pathOf, wordsAreLink } from '@/lib/permalinks';

/** Where a reference stands: in text, inside a link or a button, or where a ticket id is plain text. */
export type ReferenceAs = 'link' | 'nested' | 'plain';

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
    void navigate({ href: pathOf(link), replace: tabMoves && within });
  };
  const marks = { 'data-testid': 'reference', 'data-ref': href, 'data-named': named !== null };
  if (as === 'nested') {
    const press = (event: SyntheticEvent) => {
      // The link or the button around it must not act too: the click bubbles to it, and so does
      // Enter, which a link turns into a click of its own.
      event.stopPropagation();
      go(event);
    };
    return (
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
    );
  }
  return (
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
  );
}
