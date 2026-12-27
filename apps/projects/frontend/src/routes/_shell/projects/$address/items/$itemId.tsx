/**
 * An item's address, under its project's (F97): its link's, `items/<number>-<slug>`, its number
 * deciding and its words read for nothing, whichever folder its file is in (F185.1, F185.2), or by
 * its id. The project's route draws its timeline and goes to the item, on a phone on its Timeline
 * tab (F94.2), once it is read what the address names (`use-landing.ts`); this route draws nothing
 * of its own.
 */

import { createFileRoute } from '@tanstack/react-router';
import { readFirst, readThing } from '@/lib/screen-reads';

export const Route = createFileRoute('/_shell/projects/$address/items/$itemId')({
  loader: readFirst(({ address, itemId }: { address: string; itemId: string }, pathname) => readThing(address, pathname, itemId)),
});
