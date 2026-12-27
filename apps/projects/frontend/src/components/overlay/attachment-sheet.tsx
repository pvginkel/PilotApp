/**
 * The overlay around an attachment opened (F28.5, attachment-overlay.tsx): its head is its clip and
 * title over "Attachment of “<item>”", and the link icon and Discuss, quoting it by its link (F187.1,
 * F39.1). In its tab, where its item is a document or a review, the document's title there is the
 * link to it, opening its tab; on a phone, opened from the item's document, the link is Back to it
 * where its view lies under the attachment's, the view's own arrow Back (F98.4). Hung on nothing, as
 * a draft's material is until Create project (F36.6), its head's line is "Attachment of the draft".
 */

import { useContext, type ReactNode } from 'react';
import { Link, useRouter } from '@tanstack/react-router';
import { Paperclip } from 'lucide-react';
import { DiscussPair } from '@/components/chat/discuss-button';
import { DidNotLoad, Overlay } from '@/components/overlay/overlay';
import { LinkedText } from '@/components/shared/linked-text';
import { DocTabContext } from '@/hooks/use-doc-tabs';
import { useOverlayClose } from '@/hooks/use-overlay-close';
import { PhoneViewContext, type PhoneView } from '@/hooks/use-phone-tab';
import { useShownProject } from '@/hooks/use-project-address';
import { titleOf, type Attachment, type TimelineItem } from '@/hooks/use-timeline';
import { pathWithin } from '@/lib/project-paths';

interface AttachmentSheetProps {
  attachmentId: string;
  /** The attachment and what it hangs on, its item or none, once it is found. */
  found: { item: TimelineItem | null; attachment: Attachment } | undefined;
  /** Its read failed, or found none. */
  failed: boolean;
  /** Its body, once it is found. */
  children: ReactNode;
}

export function AttachmentSheet({ attachmentId, found, failed, children }: AttachmentSheetProps) {
  const close = useOverlayClose();
  return (
    <Overlay
      showing={`attachment ${attachmentId}`}
      titles={found && <AttachmentTitles item={found.item} attachment={found.attachment} />}
      acts={found && <DiscussPair link={found.attachment.link} name={found.attachment.title} testId="overlay" />}
      foot={null}
      onClose={close}
    >
      {failed ? <DidNotLoad /> : children}
    </Overlay>
  );
}

interface AttachmentTitlesProps {
  item: TimelineItem | null;
  attachment: Attachment;
  /** The document it was opened from, by its id. */
  document?: { documentId: string };
}

/** Its title over what it hangs on: its item, or none, a draft's material. */
export function AttachmentTitles({ item, attachment, document }: AttachmentTitlesProps) {
  const view = useContext(PhoneViewContext);
  const tab = useContext(DocTabContext) !== null;
  return (
    <>
      <h2 title={attachment.title} data-testid="overlay.title">
        <Paperclip className="icon" aria-hidden="true" /> {attachment.title}
      </h2>
      <div className="sub" data-testid="overlay.sub">
        {item === null ? (
          <span>Attachment of the draft</span>
        ) : view !== null && document !== undefined ? (
          <span>
            Attachment of{' '}
            <DocumentLink view={view} {...document} link={item.link} title={titleOf(item)} />
          </span>
        ) : tab && (document !== undefined || item.kind === 'document' || item.kind === 'review') ? (
          <span>
            Attachment of <TabDocumentLink documentId={item.id} title={titleOf(item)} />
          </span>
        ) : (
          <span>
            Attachment of “<LinkedText text={titleOf(item)} />”
          </span>
        )}
      </div>
    </>
  );
}

interface DocumentLinkProps {
  view: PhoneView;
  documentId: string;
  /** The document's item's full link. */
  link: string;
  /** The document's title. */
  title: string;
}

/**
 * On a phone, an attachment's way to its document: Back to it where its view lies under the
 * attachment's, at the document's address or at one of its blocks', by its address by id or its
 * link, where a card's document opens too, else its view pushed.
 */
function DocumentLink({ view, documentId, link, title }: DocumentLinkProps) {
  const { address } = useShownProject();
  const router = useRouter();
  const to = '/projects/$address/documents/$documentId';
  const params = { address, documentId };
  const own = pathWithin(router.buildLocation({ to, params }).pathname);
  const item = pathWithin(router.buildLocation({ to: '/projects/$address/items/$itemId', params: { address, itemId: documentId } }).pathname);
  const linked = pathWithin(new URL(link).pathname);
  const below = view.under;
  const under = below !== null && (below === own || [item, linked].some((path) => below.startsWith(`${path}/blocks/`)));
  return (
    <Link
      to={to}
      params={params}
      className="link"
      title="Open the document"
      onClick={(event) => {
        if (!under) return;
        event.preventDefault();
        view.back();
      }}
      data-testid="overlay.document-link"
    >
      “{title}”
    </Link>
  );
}

/** In an attachment's tab, the way to its item's document: its tab. */
function TabDocumentLink({ documentId, title }: { documentId: string; title: string }) {
  const { address } = useShownProject();
  return (
    <Link
      to="/projects/$address/documents/$documentId"
      params={{ address, documentId }}
      replace
      className="link"
      title="Open the document"
      data-testid="overlay.document-link"
    >
      “{title}”
    </Link>
  );
}
