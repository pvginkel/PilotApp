/**
 * The copy of what a party said in an ended turn (F185.4): its texts as written, each link of Pilot's
 * own in them the full one. A text that holds one is read for it (use-permalink.ts) in a copy of its
 * own, and a text that holds none is copied as it stands, nothing read.
 */

import { CopyButton } from '@/components/shared/copy-button';
import { useFullLinks } from '@/hooks/use-permalink';
import { ownLinksIn } from '@/lib/permalinks';

/** The copy of `said`, the turn's texts as written. */
export function ReplyCopy({ said }: { said: string }) {
  return ownLinksIn(said).some((piece) => piece.own) ? <FullLinksCopy said={said} /> : <Copy content={said} />;
}

/** The copy of a text that names things of Pilot's, each link the full one once it is read, till then as written. */
function FullLinksCopy({ said }: { said: string }) {
  return <Copy content={useFullLinks(said)} />;
}

function Copy({ content }: { content: string }) {
  return <CopyButton content={content} title="Copy the reply" noun="reply" className="-my-1 [--h:24px]" testId="chat.answer.copy" />;
}
