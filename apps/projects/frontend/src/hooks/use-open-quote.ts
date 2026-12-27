/**
 * Going to what a quote names (F39.3), from wherever its chip stands in a project: an item to its
 * address, a block to its own, which opens its document where it is a card, an ask of
 * `project.md` to the project's route's place for it (use-draft-place.ts), and a path to its file —
 * the handbook, the journal, the project document, or an attachment at its address, under its
 * item's where it hangs on one, found in the timeline's read by its batch and file name. A path
 * naming no attachment of the read goes nowhere. Each press lands again, as a link's does
 * (`use-reached.ts`).
 */

import { useCallback } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { useTabReplace } from '@/hooks/use-doc-tabs';
import { useToDraftBlock } from '@/hooks/use-draft-place';
import { useShownProject } from '@/hooks/use-project-address';
import { pressed } from '@/hooks/use-reached';
import { hungAt } from '@/hooks/use-timeline';
import { useGetProjectsTimelineByProjectId } from '@/lib/api/generated/hooks';
import type { QuoteRef } from '@/lib/chat/quotes';

const DRAFT_BLOCK = 'project.md/';

/** Going to an item's block, at its address, which opens its document where it is a card. */
export function useOpenBlock(): (itemId: string, blockId: string) => void {
  const { address } = useShownProject();
  const navigate = useNavigate();
  const replace = useTabReplace();
  return useCallback(
    (itemId, blockId) =>
      void navigate({ to: '/projects/$address/items/$itemId/blocks/$blockId', params: { address, itemId, blockId }, replace, state: pressed() }),
    [address, navigate, replace],
  );
}

export function useOpenQuote(): (quote: QuoteRef) => void {
  const { id: projectId, address } = useShownProject();
  const navigate = useNavigate();
  const replace = useTabReplace();
  const toDraftBlock = useToDraftBlock();
  const toBlock = useOpenBlock();
  const { data } = useGetProjectsTimelineByProjectId({ path: { project_id: projectId } });
  return useCallback(
    ({ kind, id }: QuoteRef) => {
      if (kind === 'item') {
        void navigate({ to: '/projects/$address/items/$itemId', params: { address, itemId: id }, replace, state: pressed() });
      } else if (kind === 'block' && id.startsWith(DRAFT_BLOCK)) {
        toDraftBlock(id.slice(DRAFT_BLOCK.length));
      } else if (kind === 'block') {
        const [itemId, blockId] = id.split('/');
        toBlock(itemId!, blockId!);
      } else if (id === 'handbook.md') {
        void navigate({ to: '/projects/$address/handbook', params: { address }, replace, state: pressed() });
      } else if (id === 'journal.md') {
        void navigate({ to: '/projects/$address/journal', params: { address }, replace, state: pressed() });
      } else if (id === 'project.md') {
        void navigate({ to: '/projects/$address/project', params: { address }, replace, state: pressed() });
      } else {
        const hung = data === undefined ? undefined : hungAt(data, id);
        if (hung === undefined) return;
        const attachmentId = hung.attachment.id;
        void (hung.item === null
          ? navigate({ to: '/projects/$address/attachments/$', params: { address, _splat: attachmentId }, replace, state: pressed() })
          : navigate({
              to: '/projects/$address/items/$itemId/attachments/$attachmentId',
              params: { address, itemId: hung.item.id, attachmentId },
              replace,
              state: pressed(),
            }));
      }
    },
    [address, data, navigate, replace, toBlock, toDraftBlock],
  );
}
