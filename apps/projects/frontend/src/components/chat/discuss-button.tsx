/**
 * Discuss (F39.1): puts what it stands on into the project's chat, the side panel opening on the
 * Chat tab, on top, the thing's link a chip at the start of the composer's field (use-discuss.ts).
 * The link icon stands immediately left of it, the two a pair (F187.1): `DiscussPair`.
 */

import { MessagesSquare } from 'lucide-react';
import { LinkButton } from '@/components/shared/link-button';
import { useDiscuss } from '@/hooks/use-discuss';
import { cn } from '@/lib/utils';

interface DiscussButtonProps {
  /** The full link of the thing it stands on. */
  link: string;
  title?: string;
  testId: string;
}

function DiscussButton({ link, title = 'Discuss: quote this into the project’s chat', testId }: DiscussButtonProps) {
  const discuss = useDiscuss();
  return (
    <button
      type="button"
      className="btn btn-ghost btn-sm btn-icon"
      onClick={() => discuss(link)}
      title={title}
      aria-label="Discuss"
      data-testid={testId}
      data-link={link}
    >
      <MessagesSquare className="icon" aria-hidden="true" />
    </button>
  );
}

interface DiscussPairProps {
  /** The full link of the thing it stands on. */
  link: string;
  /** The thing's name, which a copy of its link carries as HTML. */
  name: string;
  /** Discuss's tooltip. */
  title?: string;
  className?: string;
  /** The pair's test ids are `<testId>.link` and `<testId>.discuss`. */
  testId: string;
}

/** The link icon immediately left of Discuss, two buttons side by side (F187.1, F187.2). */
export function DiscussPair({ link, name, title, className, testId }: DiscussPairProps) {
  return (
    <span className={cn('pair', className)}>
      <LinkButton link={link} name={name} testId={`${testId}.link`} />
      <DiscussButton link={link} title={title} testId={`${testId}.discuss`} />
    </span>
  );
}
