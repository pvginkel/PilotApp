/**
 * The overlay of the project's handbook (F129.4), its journal (F169.4) and its project document,
 * `project.md` (F37.4), opening as an attachment opens: rendered, read only, no foot. Its head is its
 * title alone, led by its icon, the one on its tab (F28.2), and the link icon and Discuss, quoting it
 * by its link (F187.1, F39.1); its body its prose and its asks in their order, each ask read only
 * (D1), then Pilot's dots while a turn saves it (F35), or *Empty* while it has no text past its
 * title, as the handbook and the journal are born (F129.2, F169.1). A link in its prose to the
 * project's attached material, by its path in the project's folder, opens the attachment where it
 * hangs, the draft's material on the opening after Create (F29.3, F18.1; material-link.tsx): off a
 * phone in a tab of its own, on a phone a view pushed over this one; one naming no attachment is its
 * words alone, and any other link opens in a new browser tab. A read that fails, a draft's handbook
 * included, reads "The document did not load" (F113). What it draws is handed to it as read
 * (project-document-overlay.tsx).
 */

import type { ComponentType } from 'react';
import type { LucideIcon } from 'lucide-react';
import { DiscussPair } from '@/components/chat/discuss-button';
import { DidNotLoad, Overlay } from '@/components/overlay/overlay';
import { LinkedText } from '@/components/shared/linked-text';
import { Markdown, type DocumentLinkProps } from '@/components/shared/markdown';
import { ProseOfContext } from '@/components/shared/prose-of';
import { DocumentBlock } from '@/components/timeline/block';
import { PilotWriting } from '@/components/timeline/writing';
import type { ProjectDocument } from '@/hooks/use-document';
import { useOverlayClose } from '@/hooks/use-overlay-close';

interface ReadOnlyOverlayProps {
  projectId: string;
  read: { data: ProjectDocument | undefined; error: unknown };
  showing: string;
  /** Its path in the project's folder. */
  path: 'handbook.md' | 'journal.md' | 'project.md';
  /** What it is, which titles it where its text gives no title. */
  role: string;
  icon: LucideIcon;
  /** Draws each link in its prose to the project's attached material. */
  materialLink: ComponentType<DocumentLinkProps>;
}

export function ReadOnlyOverlay({ projectId, read: { data, error }, showing, path, role, icon: Icon, materialLink }: ReadOnlyOverlayProps) {
  const close = useOverlayClose();
  const failed = error !== null;
  const title = data?.title ?? role;
  return (
    <Overlay
      showing={showing}
      titles={
        !failed &&
        data && (
          <h2 title={title} data-testid="overlay.title">
            <Icon className="icon" aria-hidden="true" /> <LinkedText text={title} />
          </h2>
        )
      }
      doc
      acts={!failed && data && <DiscussPair link={data.link} name={title} testId="overlay" />}
      foot={null}
      onClose={close}
    >
      {failed ? (
        <DidNotLoad />
      ) : (
        data && (
          // Only the project document's blocks have links of their own (F185.1).
          <ProseOfContext.Provider value={path === 'project.md' ? data.link : null}>
            <Body document={data} documentKey={`${projectId}/${path}`} materialLink={materialLink} />
          </ProseOfContext.Provider>
        )
      )}
    </Overlay>
  );
}

interface BodyProps extends Pick<ReadOnlyOverlayProps, 'materialLink'> {
  document: ProjectDocument;
  /** Keys its blocks, `<project>/<path>`. */
  documentKey: string;
}

function Body({ document, documentKey, materialLink }: BodyProps) {
  return (
    <>
      {document.body.length === 0 ? (
        <p className="item-sub" data-testid="overlay.empty">
          Empty
        </p>
      ) : (
        <div className="sheet-doc" data-testid="overlay.document">
          {document.body.map((part, index) =>
            part.type === 'block' ? (
              <DocumentBlock key={`block ${part.block.id}`} document={documentKey} block={part.block} />
            ) : (
              <Markdown key={`prose ${index}`} text={part.markdown} materialLink={materialLink} />
            ),
          )}
        </div>
      )}
      {document.writing && <PilotWriting />}
    </>
  );
}
