/**
 * Text as every screen shows it (F91, F93): ticket ids, repos and environments link where they
 * stand, in the colour of the text around them, underlined under the mouse, and a link of Pilot's
 * own is drawn as the thing's name (F186.1, reference.tsx). Inside a link or a button, where a link
 * cannot nest, each is a span that opens it on a click or on Enter. A ticket id stays plain text
 * where a tap meant for what is around it would open the tracker, and a link of Pilot's own is its
 * name alone there: a project's tab and a steps button's name.
 */

import { useMemo, type ReactNode, type SyntheticEvent } from 'react';
import { LinksContext, useLinker } from '@/components/shared/links-context';
import { Reference } from '@/components/shared/reference';
import { useGetLinks } from '@/lib/api/generated/hooks';
import { linker, unlinked } from '@/lib/links';
import { ownLinksIn } from '@/lib/permalinks';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

/** Reads what links once for every text under it; until then, text shows unlinked. */
export function LinksProvider({ children }: { children: ReactNode }) {
  const query = useGetLinks();
  useUiStateInstrumentation('links', { isLoading: query.isLoading, error: query.error });
  const link = useMemo(() => (query.data === undefined ? unlinked : linker(query.data)), [query.data]);
  return <LinksContext.Provider value={link}>{children}</LinksContext.Provider>;
}

interface LinkedTextProps {
  text: string;
  /** The text stands inside a link or a button. */
  nested?: boolean;
  /** Whether a ticket id links, and a link of Pilot's own is a link and not its name alone; repos and environments link either way. */
  tickets?: boolean;
  /** The text is a chat message's. */
  chat?: boolean;
}

export function LinkedText({ text, nested = false, tickets = true, chat = false }: LinkedTextProps) {
  const link = useLinker();
  return ownLinksIn(text).flatMap((part, at) => {
    if (part.own) {
      const as = !tickets ? 'plain' : nested ? 'nested' : 'link';
      return [<Reference key={at} href={part.text} words={part.text} chat={chat} as={as} />];
    }
    return link(part.text).map((piece, index) => {
      if (piece.link === undefined || (!tickets && piece.link.kind === 'ticket')) return piece.text;
      const { href, title } = piece.link;
      return nested ? (
        <NestedLink key={`${at}.${index}`} href={href} title={title}>
          {piece.text}
        </NestedLink>
      ) : (
        <a key={`${at}.${index}`} className="mention" href={href} title={title} target="_blank" rel="noreferrer">
          {piece.text}
        </a>
      );
    });
  });
}

/** A link inside a link or a button, where an `<a>` cannot nest: a span that opens it. */
export function NestedLink({ href, title, children }: { href: string; title?: string; children: ReactNode }) {
  const open = (event: SyntheticEvent) => {
    // The link or the button around it must not act too: the click bubbles to it, and so does
    // Enter, which a link turns into a click of its own.
    event.preventDefault();
    event.stopPropagation();
    window.open(href, '_blank', 'noreferrer');
  };
  return (
    <span
      className="mention"
      role="link"
      tabIndex={0}
      title={title}
      data-href={href}
      onClick={open}
      onKeyDown={(event) => event.key === 'Enter' && open(event)}
    >
      {children}
    </span>
  );
}
