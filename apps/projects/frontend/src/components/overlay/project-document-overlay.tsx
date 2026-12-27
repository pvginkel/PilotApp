/**
 * The project's handbook (F129.4), its journal (F169.4) and its project document, `project.md`
 * (F37.4), each read and drawn at its own address over the project's timeline by the read-only
 * overlay (read-only-overlay.tsx). A link in its prose to the project's attached material goes by the
 * timeline's read (material-link.tsx).
 */

import { BookText, FileText, NotebookText } from 'lucide-react';
import { MaterialLink } from '@/components/overlay/material-link';
import { ReadOnlyOverlay } from '@/components/overlay/read-only-overlay';
import type { DocumentLinkProps } from '@/components/shared/markdown';
import { useHandbook, useJournal, useProjectDraft } from '@/hooks/use-document';
import { useShownProject } from '@/hooks/use-project-address';
import { useGetProjectsTimelineByProjectId } from '@/lib/api/generated/hooks';

interface ProjectDocumentOverlayProps {
  projectId: string;
}

export function HandbookOverlay({ projectId }: ProjectDocumentOverlayProps) {
  const read = useHandbook(projectId);
  return <ReadOnlyOverlay projectId={projectId} read={read} showing="handbook" path="handbook.md" role="Handbook" icon={NotebookText} materialLink={ReadMaterialLink} />;
}

export function JournalOverlay({ projectId }: ProjectDocumentOverlayProps) {
  const read = useJournal(projectId);
  return <ReadOnlyOverlay projectId={projectId} read={read} showing="journal" path="journal.md" role="Journal" icon={BookText} materialLink={ReadMaterialLink} />;
}

export function ProjectDocumentOverlay({ projectId }: ProjectDocumentOverlayProps) {
  const read = useProjectDraft(projectId, 'overlay.draft');
  return (
    <ReadOnlyOverlay
      projectId={projectId}
      read={read}
      showing="project-document"
      path="project.md"
      role="Project document"
      icon={FileText}
      materialLink={ReadMaterialLink}
    />
  );
}

/** A link to the project's attached material, with the timeline's read, which says where it hangs. */
function ReadMaterialLink(props: DocumentLinkProps) {
  const { id: projectId } = useShownProject();
  const { data } = useGetProjectsTimelineByProjectId({ path: { project_id: projectId } });
  return <MaterialLink {...props} timeline={data} />;
}
