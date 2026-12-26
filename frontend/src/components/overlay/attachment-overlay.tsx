/**
 * An attachment opened (F28.5), reader's material and never an item (F36): off a phone a tab of its
 * own, on a phone a view, under its head (attachment-sheet.tsx). Its body goes by its type
 * (attachment-view.ts): Markdown as a read-only document, its front matter left out and its fenced
 * asks plain code, never blocks; a raster image inline from its stream; an SVG inline only as an
 * image, which runs no script, its text read from the stream that serves it as a download; other
 * text in a monospace block; anything else its title, its file's name and size, and Download. What is
 * read as text is drawn by attachment-text.tsx. Opened at its address under its item's, on a phone it
 * lies over the timeline where the timeline stands. At its address under its project's, it is found
 * wherever it hangs: on nothing, as a draft's material does until Create project (F36.6), or on an
 * item.
 */

import { Download, Paperclip } from 'lucide-react';
import { AttachmentSheet } from '@/components/overlay/attachment-sheet';
import { AttachmentText, type TextView } from '@/components/overlay/attachment-text';
import { viewOf } from '@/components/overlay/attachment-view';
import { attachmentUrl, useAttachmentText } from '@/hooks/use-attachment';
import { hungById, type Attachment } from '@/hooks/use-timeline';
import { useGetProjectsTimelineByProjectId } from '@/lib/api/generated/hooks';
import { sizeOf } from '@/lib/file-size';

export { AttachmentTitles } from '@/components/overlay/attachment-sheet';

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
  // The timeline's read, which the timeline under it reports.
  const { data, error } = useGetProjectsTimelineByProjectId({ path: { project_id: projectId } });
  const hung = data && hungById(data, attachmentId);
  const found = hung !== undefined && (itemId === null || hung.item?.id === itemId) ? hung : undefined;
  const failed = error !== null || (data !== undefined && found === undefined);
  return (
    <AttachmentSheet attachmentId={attachmentId} found={found} failed={failed}>
      {found && <AttachmentBody attachment={found.attachment} />}
    </AttachmentSheet>
  );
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
        <ReadText attachment={attachment} view={view} />
      )}
    </div>
  );
}

/** What is read as text, with its read. */
function ReadText({ attachment, view }: { attachment: Attachment; view: TextView }) {
  const { data, error } = useAttachmentText(attachment.id);
  return <AttachmentText read={{ data, error }} title={attachment.title} view={view} />;
}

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
