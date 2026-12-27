/**
 * An ask of the draft's link, `project/blocks/<id>-<slug>` (F185.1), its id deciding (F185.2): the
 * project's route goes to it where an ask of the draft is gone to (`use-draft-place.ts`), the
 * Draft tab at it while the project is a draft and past Create the project document, which its
 * parent route reads, once it is read what the address names; this route draws nothing of its own.
 */

import { createFileRoute } from '@tanstack/react-router';
import { readFirst, readThing } from '@/lib/screen-reads';

export const Route = createFileRoute('/_shell/projects/$address/project/blocks/$blockId')({
  loader: readFirst(({ address, blockId }: { address: string; blockId: string }, pathname) => readThing(address, pathname, blockId)),
});
