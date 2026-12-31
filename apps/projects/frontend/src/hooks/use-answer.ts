/**
 * A person's answer to a block from the page, and Done on an action without options, with its note
 * (F17.4), as the block's controls take them and show them being saved. In a document the block
 * takes another answer once the screens have read this one back (F32.2), and a draft's ask does as
 * a document's (F47.4). Each is a press that writes, one at a time across the app (pilot-ui's use-press.ts),
 * its write use-item-writes.ts's.
 */

import { useRef, useState } from 'react';
import { usePress } from 'pilot-ui';
import type { Kept } from '@/hooks/use-item-writes';
import type { components } from '@/lib/api/generated/types';

type AnswerBody = components['schemas']['AnswerRequestSchema.bfdf230'];
type DoneBody = components['schemas']['ActionDoneRequestSchema.bfdf230'];

export interface Sent {
  /** The note under the answer: a paste-back or a No's reason; a blank one is none. */
  note?: string;
  /** Runs once the record holds it. */
  onSaved?: () => void;
}

export type Answer = (text: string, sent?: Sent) => void;

/** What is being saved, from its click until the screens read it back; one refused is none. */
export interface Saving {
  /** The answer; null for Done. */
  answer: string | null;
  note: string | null;
}

/** How a block takes an answer: its answer, its action's Done, and what is being saved. */
export interface Answering {
  answer: Answer;
  done: (sent?: Sent) => void;
  saving: Saving | null;
}

const given = (note: string | undefined) => (note === undefined || note.trim() === '' ? undefined : note);

/** A block's answering, `onAnswer` and `onDone` its writes. */
export function useAnswer(onAnswer: (body: AnswerBody) => Promise<Kept>, onDone: (body: DoneBody) => Promise<Kept>): Answering {
  const press = usePress();
  const [saving, setSaving] = useState<Saving | null>(null);
  // The block's latest write: an earlier one read back leaves a later one being saved.
  const latest = useRef(0);
  const save = (answer: string | null, note: string | undefined, onSaved: (() => void) | undefined, write: () => Promise<Kept>) => {
    press.run(() => {
      const turn = ++latest.current;
      setSaving({ answer, note: note ?? null });
      return write().then(
        ({ readBack }) => {
          onSaved?.();
          void readBack.then(() => {
            if (latest.current === turn) setSaving(null);
          });
        },
        () => setSaving(null),
      );
    });
  };
  return {
    answer: (text, { note, onSaved } = {}) => save(text, given(note), onSaved, () => onAnswer({ answer: text, note: given(note) })),
    done: ({ note, onSaved } = {}) => save(null, given(note), onSaved, () => onDone({ note: given(note) })),
    saving,
  };
}
