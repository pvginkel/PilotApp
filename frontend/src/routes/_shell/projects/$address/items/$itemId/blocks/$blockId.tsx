/**
 * A block's address, under its item's (F97): its link's, `…/blocks/<id>-<slug>`, its id the
 * longest part before a hyphen that names a block of the item (F185.2), or by its local id under
 * its item's id. The project's route draws its timeline and goes to the block, on a phone on its
 * Timeline tab, and where the block's document is a card, opens it at the block once it is read;
 * this route draws nothing of its own.
 */

import { createFileRoute } from '@tanstack/react-router';
import { readBlock, readFirst } from '@/lib/screen-reads';

export const Route = createFileRoute('/_shell/projects/$address/items/$itemId/blocks/$blockId')({
  loader: readFirst(({ address, itemId }: { address: string; itemId: string; blockId: string }, pathname) => readBlock(address, pathname, itemId)),
});
