/**
 * An attachment that is read as text, as its body shows it (F28.5): Markdown as a read-only
 * document, its front matter left out and its fenced asks plain code; an SVG as an image, which runs
 * no script; other text in a monospace block. Its text is handed to it as read (attachment-overlay.tsx).
 */

import type { AttachmentView } from '@/components/overlay/attachment-view';
import { DidNotLoad } from '@/components/overlay/overlay';
import { Markdown } from '@/components/shared/markdown';

/** The views of what is read as text. */
export type TextView = Exclude<AttachmentView, 'image' | 'file'>;

interface AttachmentTextProps {
  /** The read of its text. */
  read: { data: string | undefined; error: unknown };
  /** The attachment's title. */
  title: string;
  view: TextView;
}

export function AttachmentText({ read: { data, error }, title, view }: AttachmentTextProps) {
  if (error !== null) return <DidNotLoad />;
  if (data === undefined) return null;
  if (view === 'markdown') return <Markdown text={withoutFrontMatter(data)} />;
  if (view === 'svg') {
    return (
      <img
        className="attachment-image"
        src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(data)}`}
        alt={title}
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
