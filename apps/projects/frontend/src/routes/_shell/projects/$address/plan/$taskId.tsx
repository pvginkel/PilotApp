/**
 * A plan task's link, `plan/<id>-<slug>` (F185.1), its id deciding (F185.2): the project's route
 * goes to it in the plan, its popover off a phone and the Plan tab on one, once it is read what the
 * address names (`use-landing.ts`); this route draws nothing of its own.
 */

import { createFileRoute } from '@tanstack/react-router';
import { readFirst, readThing } from '@/lib/screen-reads';

export const Route = createFileRoute('/_shell/projects/$address/plan/$taskId')({
  loader: readFirst(({ address, taskId }: { address: string; taskId: string }, pathname) => readThing(address, pathname, taskId)),
});
