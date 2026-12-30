/**
 * The plan's open notes (F57.2), the brain's working state, read only and never counted: the
 * plan's own behind a button in the head's icon group while it has any (F2.7), a step's under it
 * in the plan popover once the step is pressed (F3.6), each with the link icon and Discuss at the
 * end of its summary's first line, which put the note into the chat (F187.1, F187.2). A plan
 * note's link lands on it (F185.6): the plan's own opens the head's notes at it, flashed (F185.7), in
 * a page that is hidden as that is shown; a step's is the plan's (`plan-popover.tsx`).
 */

import { useLayoutEffect, useState, type AnimationEvent } from 'react';
import { StickyNote } from 'lucide-react';
import { Popover } from 'pilot-ui';
import { DiscussPair } from '@/components/chat/discuss-button';
import { toMiddle } from '@/components/overlay/scroll-to';
import { LinkedText } from '@/components/shared/linked-text';
import { useFlashes, type Flashing } from '@/components/timeline/flash';
import { isOwnNote, noteKey, usePlanPlace, type PlanPlace } from '@/hooks/use-plan-place';
import { usePopoverBody } from '@/hooks/use-popover-body';
import type { ProjectHead } from '@/hooks/use-projects';
import { cn } from '@/lib/utils';

type Note = ProjectHead['notes'][number];

interface NoteListProps {
  notes: Note[];
  testId: string;
  /** The notes flashing, each by `noteKey`. */
  flashes?: Flashing;
}

/** Each note's summary, then its content; the pair at the summary's first line's end. */
export function NoteList({ notes, testId, flashes }: NoteListProps) {
  return (
    <ul className="note-list" data-testid={testId}>
      {notes.map((note) => {
        const key = noteKey(note.id);
        const flashing = flashes?.fresh.has(key) === true;
        const onAnimationEnd = (event: AnimationEvent) => {
          if (event.target === event.currentTarget) flashes!.flashed(key);
        };
        return (
          <li
            key={note.id}
            className={cn(flashing && 'flash')}
            onAnimationEnd={flashing ? onAnimationEnd : undefined}
            data-testid={`${testId}.note`}
            data-note-id={note.id}
          >
            <DiscussPair link={note.link} name={note.summary} className="note-pair" testId={`${testId}.note`} />
            <strong className="note-summary" data-testid={`${testId}.note.summary`}>
              <LinkedText text={note.summary} />
            </strong>
            <p className="note-content" data-testid={`${testId}.note.content`}>
              <LinkedText text={note.content} />
            </p>
          </li>
        );
      })}
    </ul>
  );
}

export function NotesButton({ projectId, notes }: { projectId: string; notes: Note[] }) {
  const { place, reached } = usePlanPlace(projectId);
  const [open, setOpen] = useState(false);
  const flashes = useFlashes();
  const { onOpened, onceOpened } = usePopoverBody(open);
  const goal = place !== null && isOwnNote(place) ? place : null;
  // The plan's own note a link lands on: the notes open, the note at their middle, flashed.
  const [seen, setSeen] = useState<PlanPlace | null>(null);
  if (goal !== seen) {
    setSeen(goal);
    if (goal !== null) setOpen(true);
  }
  useLayoutEffect(() => {
    if (goal === null || !open) return undefined;
    return onceOpened((list) => {
      const note = list.querySelector(`[data-note-id="${CSS.escape(goal.note!)}"]`);
      if (note !== null) {
        toMiddle(list, note);
        flashes.flash(noteKey(goal.note!));
      }
      reached(goal);
    });
  });
  if (notes.length === 0) return null;
  return (
    <Popover
      label="The plan's notes"
      anchorClassName="head-icon"
      className="notes-pop"
      testId="project.notes"
      open={open}
      onOpenChange={setOpen}
      onOpened={onOpened}
      trigger={({ open: shown, toggle }) => (
        <button
          type="button"
          className="btn btn-ghost btn-sm btn-icon"
          title="The plan's notes"
          aria-label="The plan's notes"
          aria-haspopup="dialog"
          aria-expanded={shown}
          onClick={toggle}
          data-testid="project.notes.button"
        >
          <StickyNote className="icon" aria-hidden="true" />
        </button>
      )}
    >
      <h3>The plan&rsquo;s notes</h3>
      <NoteList notes={notes} testId="project.notes.list" flashes={flashes} />
    </Popover>
  );
}
