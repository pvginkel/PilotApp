/**
 * A plan note's link, `plan/notes/<id>-<slug>` (F185.1), its id deciding (F185.2): the project's
 * route goes to it under its step in the plan, or, the plan's own, in the head's notes, once it is
 * read what the address names (`use-landing.ts`); this route draws nothing of its own.
 */

import { createFileRoute } from '@tanstack/react-router';
import { readFirst, readThing } from '@/lib/screen-reads';

export const Route = createFileRoute('/_shell/projects/$address/plan/notes/$noteId')({
  loader: readFirst(({ address, noteId }: { address: string; noteId: string }, pathname) => readThing(address, pathname, noteId)),
});
