/**
 * An item's own marks from the page, the record's writes: Read on a notice (F23.1), *Send answers*
 * on a document, its Done, which records every unanswered recommended block first (F24.3, F32.5,
 * D026), Reviewed on a review (F25.2), and Undo on a done item's answer or mark while the record
 * offers it (F14.1). Each is a press that writes, one at a time across the app (use-press.ts).
 * Every screen reads them again. Their form events are `timeline.read`'s,
 * `timeline.send`'s, `timeline.reviewed`'s and `timeline.undo`'s.
 */

import { useState } from 'react';
import { usePress } from '@/hooks/use-press';
import {
  usePostItemsDoneByItemId,
  usePostItemsReadByItemId,
  usePostItemsReviewedByItemId,
  usePostItemsUndoByItemId,
} from '@/lib/api/generated/hooks';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

type Mutation =
  | ReturnType<typeof usePostItemsReadByItemId>
  | ReturnType<typeof usePostItemsDoneByItemId>
  | ReturnType<typeof usePostItemsReviewedByItemId>
  | ReturnType<typeof usePostItemsUndoByItemId>;

/** Writes the item's mark, its form's events with it; the promise of a refused one is refused. */
function written(mutation: Mutation, form: string, itemId: string): Promise<void> {
  const fields = { item: itemId };
  trackFormSubmit(form, fields);
  return mutation.mutateAsync({ path: { item_id: itemId } }).then(
    () => trackFormSuccess(form, fields),
    (error) => {
      trackFormError(form, fields);
      throw error;
    },
  );
}

/**
 * A mark's press, whose button waits from the click until the screens read the item back, or until
 * the write is refused; `write` keeps the mark, and `onMarked` runs once the record holds it.
 */
export function useMarkPress(write: () => Promise<void>, onMarked?: () => void) {
  const press = usePress();
  const [marked, setMarked] = useState(false);
  const mark = () => {
    press.run(() =>
      write().then(
        () => {
          setMarked(true);
          onMarked?.();
        },
        () => undefined,
      ),
    );
  };
  return { mark, pending: press.held !== null || marked };
}

function useMark(mutation: Mutation, form: string, itemId: string, onMarked?: () => void) {
  return useMarkPress(() => written(mutation, form, itemId), onMarked);
}

export function useRead(itemId: string) {
  return useMark(usePostItemsReadByItemId(), 'timeline.read', itemId);
}

export function useSend(itemId: string, onSent?: () => void) {
  return useMark(usePostItemsDoneByItemId(), 'timeline.send', itemId, onSent);
}

export function useReviewed(itemId: string) {
  return useMark(usePostItemsReviewedByItemId(), 'timeline.reviewed', itemId);
}

/** The write of an Undo, whose button takes it (`Undo`, item.tsx). */
export function useUndo() {
  const undo = usePostItemsUndoByItemId();
  return (itemId: string) => written(undo, 'timeline.undo', itemId);
}
