/**
 * The writes the page makes on an item, the record's: an answer to a block and Done on an action
 * without options, saved as given, through the app (F32.1), with its note (F17.4); on a one-ask
 * item either is the item's done (F32.3). The offer of Pilot's note on an action, taken, which
 * places Pilot's job that starts the offered work, naming the note the page shows, so that a note
 * replaced meanwhile refuses it (F168.7). An item's own marks: Read on a notice (F23.1), *Send
 * answers* on a document, its Done, which records every unanswered recommended block first (F24.3,
 * F32.5, D026), Reviewed on a review (F25.2), and Undo on a done item's answer or mark while the
 * record offers it (F14.1). A wait’s request (F27.3), an opened document's *Stop and take over* and
 * its Cancel, and the acts of an item's session, Stop, Resume, Close and Retry (use-work-acts.ts).
 * A draft's ask is answered in place through the draft's own path (F47.4).
 *
 * What reads the timeline or a document holds them, and hands them to what draws its items, which
 * takes each as a call of its own and shows its wait: a press that writes, one at a time across the
 * app (pilot-ui's use-press.ts). A write's promise answers once the record holds it, and is refused where the
 * record refuses it, which the query client has toasted by then (UI-2); every screen reads again.
 * Its form's events are sent whether or not what was pressed is still drawn when the answer comes.
 */

import { useMemo } from 'react';
import { notifyManager, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { moveWork } from '@/hooks/use-project-events';
import { RESUMABLE, STOPPED_FROM, type Work } from '@/hooks/use-work-acts';
import {
  usePostItemsBlocksAnswerByItemIdAndBlockId,
  usePostItemsBlocksDoneByItemIdAndBlockId,
  usePostItemsBlocksOfferByItemIdAndBlockId,
  usePostItemsCancelByItemId,
  usePostItemsDoneByItemId,
  usePostItemsReadByItemId,
  usePostItemsRequestByItemId,
  usePostItemsReviewedByItemId,
  usePostItemsTakeOverByItemId,
  usePostItemsUndoByItemId,
  usePostProjectsDraftBlocksAnswerByProjectIdAndBlockId,
  usePostProjectsDraftBlocksDoneByProjectIdAndBlockId,
  usePostSessionsCloseBySessionId,
  usePostSessionsResumeBySessionId,
  usePostSessionsRetryBySessionId,
  usePostSessionsStopBySessionId,
} from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { UNTIL_READ } from '@/lib/api/until-read';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

type AnswerBody = components['schemas']['AnswerRequestSchema.bfdf230'];
type DoneBody = components['schemas']['ActionDoneRequestSchema.bfdf230'];

/** An answer the record holds, and when the screens have read it back. */
export interface Kept {
  readBack: Promise<void>;
}

/** The writes of a block's answer, or of its Done. */
export interface AnswerWrites {
  answer: (blockId: string, body: AnswerBody) => Promise<Kept>;
  done: (blockId: string, body: DoneBody) => Promise<Kept>;
}

/** The writes on an item, by the item's id; an act of its session answers the session as it stands. */
export interface ItemWrites {
  answer: (itemId: string, blockId: string, body: AnswerBody) => Promise<Kept>;
  done: (itemId: string, blockId: string, body: DoneBody) => Promise<Kept>;
  offer: (itemId: string, blockId: string, noteId: number) => Promise<void>;
  read: (itemId: string) => Promise<void>;
  send: (itemId: string) => Promise<void>;
  reviewed: (itemId: string) => Promise<void>;
  undo: (itemId: string) => Promise<void>;
  request: (itemId: string) => Promise<void>;
  takeOver: (itemId: string) => Promise<void>;
  cancel: (itemId: string) => Promise<void>;
  stop: (itemId: string) => Promise<Work>;
  resume: (itemId: string) => Promise<Work>;
  close: (itemId: string) => Promise<Work>;
  retry: (itemId: string) => Promise<Work>;
}

/** A form's write, `form`'s events with it, `fields` what they name it by. */
export function written<Answer>(form: string, fields: Record<string, unknown>, write: () => Promise<Answer>): Promise<Answer> {
  trackFormSubmit(form, fields);
  return write().then(
    (answer) => {
      trackFormSuccess(form, fields);
      return answer;
    },
    (error: unknown) => {
      trackFormError(form, fields);
      throw error;
    },
  );
}

/** Once the screens have been told what the query cache holds now, so that a button is not let go before they draw what it wrote. */
export const told = () => new Promise<void>((resolve) => notifyManager.schedule(() => resolve()));

/**
 * Once the screens have read a write back. By the time it answers, its hook has set their reads
 * going again; a live event may cancel one and read again, so it is read back once none is in
 * flight.
 */
function kept(queryClient: QueryClient): Kept {
  const readBack = new Promise<void>((resolve) => {
    const settle = () => void told().then(resolve);
    if (queryClient.isFetching() === 0) return settle();
    const unsubscribe = queryClient.getQueryCache().subscribe(() => {
      if (queryClient.isFetching() > 0) return;
      unsubscribe();
      settle();
    });
  });
  return { readBack };
}

/** The writes on the items of the project. */
export function useItemWrites(projectId: string): ItemWrites {
  const queryClient = useQueryClient();
  // The generated hooks read every query again once the record holds the write.
  const { mutateAsync: answer } = usePostItemsBlocksAnswerByItemIdAndBlockId();
  const { mutateAsync: done } = usePostItemsBlocksDoneByItemIdAndBlockId();
  const { mutateAsync: offer } = usePostItemsBlocksOfferByItemIdAndBlockId();
  const { mutateAsync: read } = usePostItemsReadByItemId();
  const { mutateAsync: send } = usePostItemsDoneByItemId();
  const { mutateAsync: reviewed } = usePostItemsReviewedByItemId();
  const { mutateAsync: undo } = usePostItemsUndoByItemId();
  const { mutateAsync: request } = usePostItemsRequestByItemId();
  const { mutateAsync: takeOver } = usePostItemsTakeOverByItemId();
  const { mutateAsync: cancel } = usePostItemsCancelByItemId();
  const { mutateAsync: stop } = usePostSessionsStopBySessionId();
  const { mutateAsync: resume } = usePostSessionsResumeBySessionId();
  // Pending until the timeline is read again, the item done: its question takes no second press.
  const { mutateAsync: close } = usePostSessionsCloseBySessionId(UNTIL_READ);
  const { mutateAsync: retry } = usePostSessionsRetryBySessionId();
  return useMemo(() => {
    const mark = (form: string, write: (at: { path: { item_id: string } }) => Promise<void>) => (itemId: string) =>
      written(form, { item: itemId }, () => write({ path: { item_id: itemId } }));
    // The session as it stands goes into the timeline as read, where it is still in one of `from`.
    const act =
      (form: string, from: readonly Work['state'][], write: (at: { path: { session_id: string } }) => Promise<Work>) =>
      (itemId: string) =>
        written(form, { item: itemId }, () => write({ path: { session_id: itemId } })).then(async (work) => {
          moveWork(queryClient, projectId, itemId, work, from);
          await told();
          return work;
        });
    return {
      answer: (itemId, blockId, body) =>
        written('timeline.answer', { item: itemId, block: blockId, ...body }, () => answer({ path: { item_id: itemId, block_id: blockId }, body })).then(() =>
          kept(queryClient),
        ),
      done: (itemId, blockId, body) =>
        written('timeline.done', { item: itemId, block: blockId, ...body }, () => done({ path: { item_id: itemId, block_id: blockId }, body })).then(() =>
          kept(queryClient),
        ),
      offer: (itemId, blockId, noteId) =>
        written('timeline.offer', { item: itemId, block: blockId }, () =>
          offer({ path: { item_id: itemId, block_id: blockId }, body: { note_id: noteId } }),
        ),
      read: mark('timeline.read', read),
      send: mark('timeline.send', send),
      reviewed: mark('timeline.reviewed', reviewed),
      undo: mark('timeline.undo', undo),
      request: mark('timeline.request', request),
      takeOver: mark('overlay.take-over', takeOver),
      cancel: mark('overlay.cancel', cancel),
      stop: act('timeline.stop', STOPPED_FROM, stop),
      resume: act('timeline.resume', RESUMABLE, resume),
      close: act('timeline.close', RESUMABLE, close),
      retry: act('timeline.retry', RESUMABLE, retry),
    };
  }, [queryClient, projectId, answer, done, offer, read, send, reviewed, undo, request, takeOver, cancel, stop, resume, close, retry]);
}

/** The writes of a draft's asks, answered in place through the draft (F47.4). */
export function useDraftWrites(projectId: string): AnswerWrites {
  const queryClient = useQueryClient();
  const { mutateAsync: answer } = usePostProjectsDraftBlocksAnswerByProjectIdAndBlockId();
  const { mutateAsync: done } = usePostProjectsDraftBlocksDoneByProjectIdAndBlockId();
  return useMemo(
    () => ({
      answer: (blockId, body) =>
        written('draft.answer', { project: projectId, block: blockId, ...body }, () =>
          answer({ path: { project_id: projectId, block_id: blockId }, body }),
        ).then(() => kept(queryClient)),
      done: (blockId, body) =>
        written('draft.done', { project: projectId, block: blockId, ...body }, () =>
          done({ path: { project_id: projectId, block_id: blockId }, body }),
        ).then(() => kept(queryClient)),
    }),
    [queryClient, projectId, answer, done],
  );
}
