/**
 * A list of steps behind a button, the plan's step button (F2.2, F3.1) and a work item's progress
 * button (F145.2, F145.3) alike: the donut of the steps done, in progress and the rest, and the
 * first step in progress by name, its ticket ids plain text, ", …" when more are; with none in
 * progress "Not started", "N of M done" or "All steps done". Its popover lists the steps in order, done ones ticked, every
 * step in progress highlighted, side by side (F3.4), how many are done in its heading, and beside a
 * step with open notes the sticky-note icon, listing them on hover and on a tap (F3.6), and under
 * a step with a why its why, on a line of its own (F145.3); a plan task's row, and each of its
 * notes, has the link icon and Discuss at the end of its first line, which put the task or the note
 * into the chat (F187.1, F187.2). It opens with its first step in
 * progress, or with none its first not started, at its middle. The plan's is opened by a landing in
 * it too, a step's row or a note under it flashing (`plan-popover.tsx`).
 */

import { useLayoutEffect, useRef, useState, type AnimationEvent } from 'react';
import { Check, StickyNote } from 'lucide-react';
import { toMiddle } from '@/components/overlay/scroll-to';
import { DiscussPair } from '@/components/chat/discuss-button';
import { NoteList } from '@/components/projects/plan-notes';
import { LinkedText } from '@/components/shared/linked-text';
import { Popover } from '@/components/shared/popover';
import type { Flashing } from '@/components/timeline/flash';
import type { PlanPlace } from '@/hooks/use-plan-place';
import type { ProjectHead } from '@/hooks/use-projects';
import { cn } from '@/lib/utils';
import { stepMarkLabel, stepReading, type StepMark } from '@/lib/utils/status-labels';
import { cssPx } from '@/lib/zoom';

type Note = ProjectHead['notes'][number];

export interface Step {
  id: string;
  title: string;
  mark: StepMark;
  notes?: Note[];
  /** Why the round before a repeat round's step did not settle it (F145.1); the button never shows it. */
  why?: string | null;
  /** A plan task's full link, which its row's link icon and Discuss carry. */
  link?: string;
}

interface StepsButtonProps {
  /** The steps in order. */
  steps: Step[];
  /** The popover's accessible name, and its heading before the count: "The plan". */
  name: string;
  anchorClassName: string;
  /** The button's test id, its ring's and its name's under it. */
  testId: string;
  /** The popover's test id, its heading's and its steps' under it. */
  popoverTestId: string;
  /** Whether the popover is open, where its caller keeps it, and the ask to open or close it. */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  /** Called with the popover's scrolling body once it has opened, after it is at its step in progress. */
  onOpened?: (popover: HTMLElement) => void;
  /** The rows and notes flashing, a row by its step's id and a note by `noteKey`. */
  flashes?: Flashing;
  /** The place in the plan, a note, being gone to, its step's notes shown. */
  noted?: PlanPlace | null;
}

// The least width the step's name gives way to in a tight space: about three letters and the ellipsis.
const NAME_FLOOR = 28;

export function StepsButton({ steps, name, anchorClassName, testId, popoverTestId, open, onOpenChange, onOpened, flashes, noted = null }: StepsButtonProps) {
  const done = steps.filter((step) => step.mark === 'done').length;
  const going = steps.filter((step) => step.mark === 'now').map((step) => step.title);
  const reading = stepReading({ done, total: steps.length, in_progress: going });
  const button = useRef<HTMLButtonElement>(null);
  // No CSS width is the lesser of a length and the content's, so the anchor's least width is set
  // here, from the button and its name measured whole: the button with its name at the floor, or
  // whole where the name is shorter.
  useLayoutEffect(() => {
    const own = button.current!;
    const anchor = own.parentElement!;
    anchor.style.minWidth = '';
    const width = cssPx(own.querySelector('.step-name')!.getBoundingClientRect().width);
    anchor.style.minWidth = `${cssPx(own.getBoundingClientRect().width) - width + Math.min(NAME_FLOOR, width)}px`;
  }, [reading.text, reading.more]);
  const tooltip = stepsTooltip(done, steps.length, going);
  return (
    <Popover
      label={name}
      anchorClassName={cn('steps-anchor', anchorClassName)}
      className="plan-pop"
      testId={popoverTestId}
      open={open}
      onOpenChange={onOpenChange}
      onOpened={(body) => {
        showCurrentStep(body);
        onOpened?.(body);
      }}
      trigger={({ open, toggle }) => (
        <button
          ref={button}
          type="button"
          className="btn btn-sm"
          title={tooltip}
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={toggle}
          data-testid={testId}
        >
          <StepRing done={done} now={going.length} total={steps.length} testId={`${testId}.ring`} />
          <span className="step-name" data-testid={`${testId}.name`}>
            <LinkedText text={reading.text} nested tickets={false} />
          </span>
          {reading.more && <span className="step-more">, …</span>}
        </button>
      )}
    >
      <h3 data-testid={`${popoverTestId}.heading`}>
        {name}
        {steps.length > 0 && ` · ${done} of ${steps.length} done`}
      </h3>
      <ol>
        {steps.map((step) => (
          <StepRow key={step.id} step={step} testId={`${popoverTestId}.step`} flashes={flashes} noted={noted?.step === step.id ? noted : null} />
        ))}
      </ol>
    </Popover>
  );
}

/**
 * Scrolls a list of steps so that its first step in progress, or with none its first not started,
 * stands at the middle of `scroller`, the box the list scrolls in; a step too near an end of the
 * list for that stays as near the middle as the list's end lets it.
 */
export function showCurrentStep(scroller: HTMLElement): void {
  const step = scroller.querySelector('.plan-step.now') ?? scroller.querySelector('.plan-step.pending');
  if (step !== null) toMiddle(scroller, step);
}


/** The button's title: how many steps are done and which are in progress. */
export const stepsTooltip = (done: number, total: number, going: string[]) =>
  `${done} of ${total} steps done${going.length > 0 ? ` · in progress: ${going.join('; ')}` : ''}`;

const RADIUS = 6;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

/**
 * The steps as a donut from twelve o'clock: those done, then those in progress, then the rest.
 * Counts, not places: steps run side by side.
 */
export function StepRing({ done, now, total, testId }: { done: number; now: number; total: number; testId: string }) {
  const counted = (
    [
      ['done', done],
      ['now', now],
      ['rest', total - done - now],
    ] as const
  ).filter(([, count]) => count > 0);
  const parts = counted.length > 0 ? counted : ([['rest', 1]] as const);
  const steps = Math.max(1, total);
  const lengths = parts.map(([, count]) => (count / steps) * CIRCUMFERENCE);
  // Each part stops one unit short of the next, so the parts read apart.
  const gap = parts.length > 1 ? 1 : 0;
  return (
    <svg className="plan-ring" viewBox="0 0 16 16" aria-hidden="true" data-testid={testId}>
      {parts.map(([part], index) => (
        <circle
          key={part}
          className={part}
          cx="8"
          cy="8"
          r={RADIUS}
          strokeDasharray={`${Math.max(0.5, lengths[index] - gap).toFixed(2)} ${CIRCUMFERENCE.toFixed(2)}`}
          strokeDashoffset={(-lengths.slice(0, index).reduce((sum, length) => sum + length, 0)).toFixed(2)}
        />
      ))}
    </svg>
  );
}

interface StepRowProps {
  step: Step;
  testId: string;
  /** The rows and notes flashing, a row by its step's id and a note by `noteKey`. */
  flashes?: Flashing;
  /** The place in the plan, a note under it, being gone to: its notes then shown as after a tap. */
  noted?: PlanPlace | null;
}

export function StepRow({ step, testId, flashes, noted = null }: StepRowProps) {
  const { mark } = step;
  // The notes list while the mouse is over the icon, or after a tap or a click on it until the next,
  // or a note under it gone to.
  const [hovered, setHovered] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [goneTo, setGoneTo] = useState<PlanPlace | null>(null);
  if (noted !== goneTo) {
    setGoneTo(noted);
    if (noted !== null) setPinned(true);
  }
  const notes = step.notes ?? [];
  const shown = notes.length > 0 && (hovered || pinned);
  const flashing = flashes?.fresh.has(step.id) === true;
  const onAnimationEnd = (event: AnimationEvent) => {
    if (event.target === event.currentTarget) flashes!.flashed(step.id);
  };
  return (
    <li
      className={cn('plan-step', mark, flashing && 'flash')}
      onPointerLeave={() => setHovered(false)}
      onAnimationEnd={flashing ? onAnimationEnd : undefined}
      data-testid={testId}
      data-state={mark}
      data-step-id={step.id}
    >
      <span className="mark" role="img" aria-label={stepMarkLabel(mark)}>
        {mark === 'done' && <Check className="icon" aria-hidden="true" />}
      </span>
      <span className="step-title" data-testid={`${testId}.title`}>
        {step.link !== undefined && <DiscussPair link={step.link} name={step.title} className="row-pair" testId={testId} />}
        <LinkedText text={step.title} />
        {step.why != null && (
          <span className="why" data-testid={`${testId}.why`}>
            <LinkedText text={step.why} />
          </span>
        )}
      </span>
      {notes.length > 0 && (
        <button
          type="button"
          className="step-notes"
          title="The step's notes"
          aria-label="The step's notes"
          aria-expanded={shown}
          onPointerEnter={(event) => event.pointerType === 'mouse' && setHovered(true)}
          onClick={() => setPinned(!pinned)}
          data-testid={`${testId}.notes-button`}
        >
          <StickyNote className="icon" aria-hidden="true" />
        </button>
      )}
      {shown && <NoteList notes={notes} testId={`${testId}.notes`} flashes={flashes} />}
    </li>
  );
}
