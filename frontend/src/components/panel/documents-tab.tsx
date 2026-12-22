/**
 * The panel's Documents tab (F37): at its top the find field, "Find a document", the project
 * list's (F37.5); then the project document, read only (F37.4), the handbook under it (F129.4) and
 * the journal under that (F169.4), each named by its title once read, as the project document is;
 * then the attachments, newest first, each with its title and its item and stamp, the files
 * attached in one call together under their folder (F37.1); then the timeline's documents and
 * reviews, newest first, each with its state, Open, *Unsent* (D026) or Done, and its stamp (F37.2).
 * Each opens at its address: off a phone in its tab, on a phone a view. The project document's row
 * is named "Project document" until its title is read; under the headings stands nothing while the
 * tab's read is under way, and "None yet." under a list read empty; a failed read says so in the
 * lists' place (F113). A draft's lists the attachments alone, what Pilot attached so far in its
 * definition chat, hung on nothing, each with its stamp (F46.3, F36.6): its project document is its
 * Draft tab, and it has no timeline.
 *
 * The find field filters every row as it is typed, on its title and the line under it but for the
 * stamp: the project's own documents, the attachments, a batch's files on their folder's row too,
 * and the timeline's documents. While it has text a list with no match goes, its heading with it,
 * and where nothing in the tab matches one muted line says so; Esc clears it. The lists drawn again
 * as they are read leave the field where it stands, its focus and its caret kept.
 */

import { useState, type ReactNode } from 'react';
import { Link } from '@tanstack/react-router';
import { BookOpen, BookText, FileText, Folder, NotebookText, Paperclip, type LucideIcon } from 'lucide-react';
import { FindField } from '@/components/shared/find-field';
import { Time } from '@/components/shared/time';
import { isUnsent } from '@/components/timeline/document-state';
import { useTabReplace } from '@/hooks/use-doc-tabs';
import type { Batch, PanelLists, PanelRead } from '@/hooks/use-panel';
import { useShownProject } from '@/hooks/use-project-address';
import { titleOf, type Attachment, type TimelineItem } from '@/hooks/use-timeline';
import { useGetProjectsHandbookByProjectId, useGetProjectsJournalByProjectId } from '@/lib/api/generated/hooks';
import { escapeClears } from '@/lib/keys';

interface DocumentsTabProps {
  projectId: string;
  /** The project is a draft. */
  draft: boolean;
  documents: { projectDocument: string | null; lists: PanelRead };
}

export function DocumentsTab({ projectId, draft, documents: { projectDocument, lists } }: DocumentsTabProps) {
  const { address } = useShownProject();
  const replace = useTabReplace();
  const [find, setFind] = useState('');
  const finding = find.trim().toLowerCase();
  const own = useOwnDocuments(projectId, draft, projectDocument).filter((row) => holds(finding, row.title, row.kind));
  const found = typeof lists === 'string' ? null : foundLists(lists, finding);
  const shows = (list: unknown[] | undefined) => finding === '' || (list !== undefined && list.length > 0);
  const none = finding !== '' && found !== null && own.length + found.batches.length + (draft ? 0 : found.documents.length) === 0;
  return (
    <div className="docs" data-testid="panel.documents">
      <DocumentsFind find={find} onFind={setFind} />
      {own.length > 0 && (
        <ul>
          {own.map((row) => (
            <li key={row.to}>
              <Link to={row.to} params={{ address }} replace={replace} className="doc-row" data-testid={row.testId}>
                <Row icon={<row.Icon className="icon" aria-hidden="true" />} title={row.title}>
                  {row.kind}
                </Row>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {lists === 'failed' ? (
        <p className="none failed" data-testid="panel.documents.failed">
          The documents did not load.
        </p>
      ) : (
        <>
          {shows(found?.batches) && <h3>Attachments</h3>}
          {found !== null && shows(found.batches) && <Attachments address={address} draft={draft} batches={found.batches} />}
          {!draft && shows(found?.documents) && <h3>In the timeline</h3>}
          {!draft && found !== null && shows(found.documents) && <TimelineDocuments address={address} documents={found.documents} />}
          {none && <NoneMatches find={find} />}
        </>
      )}
    </div>
  );
}

/** The tab's find field (F37.5), the project list's, Esc clearing it. */
function DocumentsFind({ find, onFind }: { find: string; onFind: (text: string) => void }) {
  return (
    <FindField
      value={find}
      onChange={onFind}
      placeholder="Find a document"
      onKeyDown={escapeClears(find, () => onFind(''))}
      testId="panel.documents.find"
    />
  );
}

function NoneMatches({ find }: { find: string }) {
  return (
    <p className="none found-none" data-testid="panel.documents.none">
      No document matches “{find.trim()}”
    </p>
  );
}

/** Whether a row's title or the line under it holds what the find field holds, in any case; every row does while it holds nothing. */
function holds(finding: string, ...words: (string | null)[]): boolean {
  return finding === '' || words.some((word) => word !== null && word.toLowerCase().includes(finding));
}

/** One of the project's own documents: where it opens, its icon, its title, and its kind, the line under it. */
interface OwnDocument {
  to: '/projects/$address/project' | '/projects/$address/handbook' | '/projects/$address/journal';
  Icon: LucideIcon;
  title: string;
  kind: string;
  testId: string;
}

/** The project's own documents, each named by its title once read: none on a draft. */
function useOwnDocuments(projectId: string, draft: boolean, projectDocument: string | null): OwnDocument[] {
  const options = { refetchOnWindowFocus: 'always' as const, enabled: !draft };
  const handbook = useGetProjectsHandbookByProjectId({ path: { project_id: projectId } }, options);
  const journal = useGetProjectsJournalByProjectId({ path: { project_id: projectId } }, options);
  if (draft) return [];
  return [
    { to: '/projects/$address/project', Icon: FileText, title: projectDocument ?? 'Project document', kind: 'Project document', testId: 'panel.project-document' },
    { to: '/projects/$address/handbook', Icon: NotebookText, title: handbook.data?.title ?? 'Handbook', kind: 'Handbook', testId: 'panel.handbook' },
    { to: '/projects/$address/journal', Icon: BookText, title: journal.data?.title ?? 'Journal', kind: 'Journal', testId: 'panel.journal' },
  ];
}

/** A batch and those of its files the find field finds: all of them where the field is empty or the batch's own row matches. */
interface FoundBatch {
  batch: Batch;
  files: Attachment[];
}

interface FoundLists {
  batches: FoundBatch[];
  documents: TimelineItem[];
}

/** The lists' rows the find field finds: a single attachment on its title and its item's, a batch's file on its own and its folder's row, a document on its title and its state. */
function foundLists({ batches, documents }: PanelLists, finding: string): FoundLists {
  return {
    batches: batches.flatMap((batch) => {
      const item = batch.item === null ? null : titleOf(batch.item);
      if (batch.attachments.length === 1) return holds(finding, batch.attachments[0].title, item) ? [{ batch, files: batch.attachments }] : [];
      if (holds(finding, batchTitle(batch.attachments), item)) return [{ batch, files: batch.attachments }];
      const files = batch.attachments.filter((attachment) => holds(finding, attachment.title, attachment.filename));
      return files.length === 0 ? [] : [{ batch, files }];
    }),
    documents: documents.filter((item) => holds(finding, titleOf(item), STATES[stateOf(item)])),
  };
}

interface AttachmentsProps {
  address: string;
  draft: boolean;
  batches: FoundBatch[];
}

function Attachments({ address, draft, batches }: AttachmentsProps) {
  if (batches.length === 0) return <NoAttachments draft={draft} />;
  return (
    <ul data-testid="panel.attachments">
      {batches.map(({ batch, files }) =>
        batch.attachments.length === 1 ? (
          <li key={batch.batch}>
            <AttachmentRow address={address} item={batch.item} attachment={batch.attachments[0]}>
              <Hung item={batch.item} at={batch.attachments[0].copied_at} />
            </AttachmentRow>
          </li>
        ) : (
          <BatchRows key={batch.batch} address={address} batch={batch} files={files} />
        ),
      )}
    </ul>
  );
}

function NoAttachments({ draft }: { draft: boolean }) {
  return (
    <p className="none" data-testid="panel.attachments.none">
      {draft
        ? 'None yet. Pilot attaches here what you point it at in the chat: a card, a handover, a design.'
        : 'None yet. A session attaches reader’s material here: a design, a survey, a log.'}
    </p>
  );
}

/** A new project's Documents tab, before its draft exists: its find field, and nothing attached yet. */
export function NewDocumentsTab() {
  const [find, setFind] = useState('');
  return (
    <div className="docs" data-testid="panel.documents">
      <DocumentsFind find={find} onFind={setFind} />
      {find.trim() === '' ? (
        <>
          <h3>Attachments</h3>
          <NoAttachments draft />
        </>
      ) : (
        <NoneMatches find={find} />
      )}
    </div>
  );
}

function TimelineDocuments({ address, documents }: { address: string; documents: TimelineItem[] }) {
  if (documents.length === 0) {
    return (
      <p className="none" data-testid="panel.timeline-documents.none">
        None yet.
      </p>
    );
  }
  return (
    <ul data-testid="panel.timeline-documents">
      {documents.map((item) => (
        <li key={item.id}>
          <DocumentRow address={address} item={item} />
        </li>
      ))}
    </ul>
  );
}

/** A row's icon, its title, and the line under it. */
function Row({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <>
      {icon}
      <span className="t">
        <span className="title" title={title} data-testid="panel.row.title">
          {title}
        </span>
        <span className="sub" data-testid="panel.row.sub">
          {children}
        </span>
      </span>
    </>
  );
}

/** What an attachment hangs on, and when it was copied in: its item's title and the stamp, or the stamp alone. */
function Hung({ item, at }: { item: TimelineItem | null; at: string }) {
  return (
    <>
      {item !== null && `${titleOf(item)} · `}
      <Time at={at} format="stamp" />
    </>
  );
}

interface AttachmentRowProps {
  address: string;
  item: TimelineItem | null;
  attachment: Attachment;
  /** The line under its title. */
  children: ReactNode;
}

/** An attachment, opening at its address under its item's (F28.5), or under its project's where it hangs on none. */
function AttachmentRow({ address, item, attachment, children }: AttachmentRowProps) {
  const row = (
    <Row icon={<Paperclip className="icon" aria-hidden="true" />} title={attachment.title}>
      {children}
    </Row>
  );
  const replace = useTabReplace();
  const props = { replace, className: 'doc-row', 'data-testid': 'panel.attachment', 'data-attachment-id': attachment.id };
  return item === null ? (
    <Link to="/projects/$address/attachments/$" params={{ address, _splat: attachment.id }} {...props}>
      {row}
    </Link>
  ) : (
    <Link to="/projects/$address/items/$itemId/attachments/$attachmentId" params={{ address, itemId: item.id, attachmentId: attachment.id }} {...props}>
      {row}
    </Link>
  );
}

/** Files attached in one call: their folder, with their item and stamp, and each file found under it by its title and file name. */
function BatchRows({ address, batch, files }: { address: string; batch: Batch; files: Attachment[] }) {
  const { item, attachments } = batch;
  return (
    <li className="doc-batch" data-testid="panel.batch" data-batch={batch.batch}>
      <div className="doc-row" data-testid="panel.batch.head">
        <Row icon={<Folder className="icon" aria-hidden="true" />} title={batchTitle(attachments)}>
          <Hung item={item} at={attachments[0].copied_at} />
        </Row>
      </div>
      <ul>
        {files.map((attachment) => (
          <li key={attachment.id}>
            <AttachmentRow address={address} item={item} attachment={attachment}>
              {attachment.filename}
            </AttachmentRow>
          </li>
        ))}
      </ul>
    </li>
  );
}

/** A batch's title: its folder, or how many files it holds where it has none. */
const batchTitle = (attachments: Attachment[]): string => folderOf(attachments) ?? `${attachments.length} files`;

/**
 * The folder files attached in one call came from: the last name of the directory their sources
 * (`<environment>:<path>`) share; none where a source is not known or they share none.
 */
function folderOf(attachments: Attachment[]): string | null {
  let shared: string[] | null = null;
  for (const { source } of attachments) {
    if (source === null) return null;
    const directory = source.slice(source.indexOf(':') + 1).split('/').slice(0, -1);
    if (shared === null) shared = directory;
    else {
      let same = 0;
      while (same < shared.length && shared[same] === directory[same]) same += 1;
      shared = shared.slice(0, same);
    }
  }
  return shared?.filter((name) => name !== '').at(-1) ?? null;
}

const STATES = { open: 'Open', unsent: 'Unsent', done: 'Done' } as const;

const stateOf = (item: TimelineItem): keyof typeof STATES => (item.done !== null ? 'done' : isUnsent(item) ? 'unsent' : 'open');

/** A document or review of the timeline, opening at the document's address (F97). */
function DocumentRow({ address, item }: { address: string; item: TimelineItem }) {
  const state = stateOf(item);
  const Icon = item.kind === 'review' ? BookOpen : FileText;
  const replace = useTabReplace();
  return (
    <Link
      to="/projects/$address/documents/$documentId"
      params={{ address, documentId: item.id }}
      replace={replace}
      className="doc-row"
      data-testid="panel.document"
      data-item-id={item.id}
      data-state={state}
    >
      <Row icon={<Icon className="icon" aria-hidden="true" />} title={titleOf(item)}>
        {STATES[state]} · <Time at={item.created_at} format="stamp" />
      </Row>
    </Link>
  );
}
