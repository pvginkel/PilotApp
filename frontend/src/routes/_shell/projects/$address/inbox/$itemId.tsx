/**
 * A registered document's link, under its project's, `inbox/<number>-<slug>` (F185.1): an item's
 * address as `items/` gives it, the number deciding, whichever folder its file is in (F185.2).
 */

import { createFileRoute } from '@tanstack/react-router';
import { readFirst, readThing } from '@/lib/screen-reads';

export const Route = createFileRoute('/_shell/projects/$address/inbox/$itemId')({
  loader: readFirst(({ address, itemId }: { address: string; itemId: string }, pathname) => readThing(address, pathname, itemId)),
});
