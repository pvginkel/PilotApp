/** Which of the app's addresses name a thing of the record's (F185.1), as the app's own routes read them. */

import type { useRouter } from '@tanstack/react-router';

/** The routes whose address names a thing of the record's: the project, and each thing's link and address by id (F185.1). */
const THINGS = new Set([
  '/_shell/projects/$address',
  '/_shell/projects/$address/items/$itemId',
  '/_shell/projects/$address/inbox/$itemId',
  '/_shell/projects/$address/items/$itemId/blocks/$blockId',
  '/_shell/projects/$address/inbox/$itemId/blocks/$blockId',
  '/_shell/projects/$address/items/$itemId/attachments/$attachmentId',
  '/_shell/projects/$address/documents/$documentId',
  '/_shell/projects/$address/documents/$documentId/clarification',
  '/_shell/projects/$address/documents/$documentId/attachments/$attachmentId',
  '/_shell/projects/$address/attachments/$',
  '/_shell/projects/$address/project',
  '/_shell/projects/$address/project-document',
  '/_shell/projects/$address/project/blocks/$blockId',
  '/_shell/projects/$address/handbook',
  '/_shell/projects/$address/journal',
  '/_shell/projects/$address/plan/$taskId',
  '/_shell/projects/$address/plan/notes/$noteId',
]);

/** Whether `href` is a thing's address, or none of the app's: what a link that names nothing is broken at. */
export function thingOrNothingAt(router: ReturnType<typeof useRouter>, href: string): boolean {
  const [, params, route] = router.getMatchedRoutes(new URL(href).pathname);
  // A path no route takes whole is matched loosely, the rest of it under `**`.
  return route === undefined || '**' in params || THINGS.has(route.id);
}
