/**
 * An attachment opened (F28.5), reader's material and never an item (F36): off a phone a tab of its
 * own, on a phone a view. Its head is its clip and title over "Attachment of “<item>”", and the
 * link icon and Discuss, quoting it by its link (F187.1, F39.1). In its tab, where its item is a
 * document or a review, the document's title there is the link to it, opening its tab; on a phone, opened
 * from the item's document, the link is Back to it where its view lies under the attachment's,
 * the view's own arrow Back (F98.4). Its body goes by its type: Markdown as a read-only document, its
 * front matter left out and its fenced asks plain code, never blocks; a raster image inline from
 * its stream; an SVG inline only as an image, which runs no script, its text read from the stream
 * that serves it as a download; other text in a monospace block; anything else its title, its
 * file's name and size, and Download. Opened at its address under its item's, on a phone it lies
 * over the timeline where the timeline stands. At its address under its project's, it is found wherever it
 * hangs: on nothing, as a draft's material does until Create project (F36.6), its head's line then
 * "Attachment of the draft", or on an item.
 */

import { useContext } from 'react';
import { Link, useRouter } from '@tanstack/react-router';
import { Download, Paperclip } from 'lucide-react';
import { DiscussPair } from '@/components/chat/discuss-button';
import { DidNotLoad, Overlay } from '@/components/overlay/overlay';
import { LinkedText } from '@/components/shared/linked-text';
import { Markdown } from '@/components/shared/markdown';
import { attachmentUrl, useAttachmentText } from '@/hooks/use-attachment';
import { DocTabContext } from '@/hooks/use-doc-tabs';
import { useOverlayClose } from '@/hooks/use-overlay-close';
import { PhoneViewContext, type PhoneView } from '@/hooks/use-phone-tab';
import { useShownProject } from '@/hooks/use-project-address';
import { hungById, titleOf, type Attachment, type TimelineItem } from '@/hooks/use-timeline';
import { useGetProjectsTimelineByProjectId } from '@/lib/api/generated/hooks';
import { sizeOf } from '@/lib/file-size';
import { pathWithin } from '@/lib/project-paths';

interface AttachmentOverlayProps {
  projectId: string;
  attachmentId: string;
  /** The item at whose address it is opened, by its id; none at its address under the project's. */
  itemId: string | null;
}

/**
 * An attachment of the project: at its address under its item's, that item's; at its address under
 * the project's, wherever it hangs. It is the one overlay at both, so that the bar taking the
 * attachment's link in the place of its item's address keeps it, its body, scroll and focus.
 */
export function AttachmentOverlay({ projectId, attachmentId, itemId }: AttachmentOverlayProps) {
  const close = useOverlayClose();
  // The timeline's read, which the timeline under it reports.
  const { data, error } = useGetProjectsTimelineByProjectId({ path: { project_id: projectId } });
  const hung = data && hungById(data, attachmentId);
  const found = hung !== undefined && (itemId === null || hung.item?.id === itemId) ? hung : undefined;
  const failed = error !== null || (data !== undefined && found === undefined);
  return (
    <Overlay
      showing={`attachment ${attachmentId}`}
      titles={found && <AttachmentTitles item={found.item} attachment={found.attachment} />}
      acts={found && <DiscussPair link={found.attachment.link} name={found.attachment.title} testId="overlay" />}
      foot={null}
      onClose={close}
    >
      {failed ? <DidNotLoad /> : found && <AttachmentBody attachment={found.attachment} />}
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

/** The raster images the stream serves inline as themselves (attachment_service.py's `RASTER_IMAGES`). */
const RASTER_IMAGES = new Set(['image/avif', 'image/bmp', 'image/gif', 'image/jpeg', 'image/png', 'image/webp']);

type View = 'markdown' | 'image' | 'svg' | 'text' | 'file';

function viewOf(contentType: string): View {
  const essence = contentType.split(';')[0].trim().toLowerCase();
  if (essence === 'text/markdown') return 'markdown';
  if (RASTER_IMAGES.has(essence)) return 'image';
  if (essence === 'image/svg+xml') return 'svg';
  // The stream serves every text but HTML as plain text.
  if (essence.startsWith('text/') && essence !== 'text/html') return 'text';
  return 'file';
}

export function AttachmentBody({ attachment }: { attachment: Attachment }) {
  const view = viewOf(attachment.content_type);
  return (
    <div className="attachment-view" data-testid="overlay.attachment" data-view={view}>
      {view === 'image' ? (
        <img className="attachment-image" src={attachmentUrl(attachment.id)} alt={attachment.title} data-testid="overlay.attachment.image" />
      ) : view === 'file' ? (
        <FileCard attachment={attachment} />
      ) : (
        <TextView attachment={attachment} view={view} />
      )}
    </div>
  );
}

/** What is read as text: Markdown, an SVG, plain text. */
function TextView({ attachment, view }: { attachment: Attachment; view: 'markdown' | 'svg' | 'text' }) {
  const { data, error } = useAttachmentText(attachment.id);
  if (error !== null) return <DidNotLoad />;
  if (data === undefined) return null;
  if (view === 'markdown') return <Markdown text={withoutFrontMatter(data)} />;
  if (view === 'svg') {
    return (
      <img
        className="attachment-image"
        src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(data)}`}
        alt={attachment.title}
        data-testid="overlay.attachment.image"
      />
    );
  }
  return (
    <pre className="attachment-text" data-testid="overlay.attachment.text">
      {data}
    </pre>
  );
}

const FRONT_MATTER = /^---[ \t]*\r?\n[\s\S]*?\r?\n---[ \t]*(?:\r?\n|$)/;

/** A Markdown file's text less its front matter, which is no reading matter. */
const withoutFrontMatter = (text: string) => text.replace(FRONT_MATTER, '');

function FileCard({ attachment }: { attachment: Attachment }) {
  return (
    <div className="attachment-file">
      <Paperclip className="icon" aria-hidden="true" />
      <span className="t">
        <span className="title" data-testid="overlay.attachment.file-title">
          {attachment.title}
        </span>
        <span className="sub" data-testid="overlay.attachment.size">
          {attachment.filename} · {sizeOf(attachment.size)}
        </span>
      </span>
      <button
        type="button"
        className="btn"
        onClick={() => window.open(attachmentUrl(attachment.id))}
        title={`Download ${attachment.filename}`}
        data-testid="overlay.attachment.download"
      >
        <Download className="icon" aria-hidden="true" />
        Download
      </button>
    </div>
  );
}
