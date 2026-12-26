/**
 * A link in the prose of the project document, the handbook or the journal to the project's attached
 * material (F29.3), by its path in the project's folder: the attachment where it hangs, at its
 * address under its item's or, hung on nothing, the project's. One naming no attachment is its words
 * alone, as each is until the timeline is read.
 */

import { Link } from '@tanstack/react-router';
import type { DocumentLinkProps } from '@/components/shared/markdown';
import { useTabReplace } from '@/hooks/use-doc-tabs';
import { useShownProject } from '@/hooks/use-project-address';
import { hungAt, pathOfLink } from '@/hooks/use-timeline';
import type { components } from '@/lib/api/generated/types';

type Timeline = components['schemas']['TimelineSchema.1fdd8ae'];

interface MaterialLinkProps extends DocumentLinkProps {
  /** The project's timeline, once read. */
  timeline: Timeline | undefined;
}

export function MaterialLink({ href, children, timeline }: MaterialLinkProps) {
  const { address } = useShownProject();
  const replace = useTabReplace();
  const hung = timeline === undefined ? undefined : hungAt(timeline, pathOfLink(href));
  if (hung === undefined) return <>{children}</>;
  const attachmentId = hung.attachment.id;
  return hung.item === null ? (
    <Link
      to="/projects/$address/attachments/$"
      params={{ address, _splat: attachmentId }}
      replace={replace}
      data-testid="overlay.material-link"
    >
      {children}
    </Link>
  ) : (
    <Link
      to="/projects/$address/items/$itemId/attachments/$attachmentId"
      params={{ address, itemId: hung.item.id, attachmentId }}
      replace={replace}
      data-testid="overlay.material-link"
    >
      {children}
    </Link>
  );
}
