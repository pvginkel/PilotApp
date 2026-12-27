/**
 * The project document's link, `project`, `project.md`'s under its project's (F185.1), as its
 * address `project-document` is: the project's route opens the document, off a phone in its tab,
 * on a phone a view over the timeline, once it is read; this route draws nothing of its own.
 */

import { createFileRoute } from '@tanstack/react-router';
import { readFirst, readProjectDocument } from '@/lib/screen-reads';

export const Route = createFileRoute('/_shell/projects/$address/project')({
  loader: readFirst(({ address }: { address: string }) => readProjectDocument(address)),
});
