/**
 * The panel's Documents tab (F37), its lists drawn by documents-list.tsx from what is read: the
 * timeline and the project document by the panel (use-panel.ts), the titles of the handbook and the
 * journal here, none on a draft, which has neither.
 */

import { useState } from 'react';
import { DocumentsFind, DocumentsList, NoAttachments, NoneMatches } from '@/components/panel/documents-list';
import type { PanelRead } from '@/hooks/use-panel';
import { useGetProjectsHandbookByProjectId, useGetProjectsJournalByProjectId } from '@/lib/api/generated/hooks';

interface DocumentsTabProps {
  projectId: string;
  /** The project is a draft. */
  draft: boolean;
  documents: { projectDocument: string | null; lists: PanelRead };
}

export function DocumentsTab({ projectId, draft, documents: { projectDocument, lists } }: DocumentsTabProps) {
  const options = { refetchOnWindowFocus: 'always' as const, enabled: !draft };
  const handbook = useGetProjectsHandbookByProjectId({ path: { project_id: projectId } }, options);
  const journal = useGetProjectsJournalByProjectId({ path: { project_id: projectId } }, options);
  const titles = { projectDocument, handbook: handbook.data?.title ?? null, journal: journal.data?.title ?? null };
  return <DocumentsList draft={draft} titles={titles} lists={lists} />;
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
