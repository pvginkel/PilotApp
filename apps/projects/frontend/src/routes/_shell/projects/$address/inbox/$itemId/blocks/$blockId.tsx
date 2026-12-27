/** A block's link under a registered document's (F185.1): a block's address as `items/` gives it. */

import { createFileRoute } from '@tanstack/react-router';
import { readBlock, readFirst } from '@/lib/screen-reads';

export const Route = createFileRoute('/_shell/projects/$address/inbox/$itemId/blocks/$blockId')({
  loader: readFirst(({ address, itemId }: { address: string; itemId: string; blockId: string }, pathname) => readBlock(address, pathname, itemId)),
});
