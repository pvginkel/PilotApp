/**
 * Discuss (F39.1): puts what it stands on into the project's chat, the side panel opening on the
 * Chat tab, on top, the thing's link a chip at the start of the composer's field (use-discuss.ts).
 */

import { MessagesSquare } from 'lucide-react';
import { useDiscuss } from '@/hooks/use-discuss';
import { cn } from '@/lib/utils';

interface DiscussButtonProps {
  /** The full link of the thing it stands on. */
  link: string;
  title?: string;
  className?: string;
  testId: string;
}

export function DiscussButton({ link, title = 'Discuss: quote this into the project’s chat', className, testId }: DiscussButtonProps) {
  const discuss = useDiscuss();
  return (
    <button
      type="button"
      className={cn('btn btn-ghost btn-sm btn-icon', className)}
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
