/**
 * The step button (F2.2) and the plan it opens (F3.1): the plan's steps behind the steps' button,
 * each step's open notes beside it (F3.6). On the phone the head's donut alone stands for the button,
 * a tap on it showing the Plan tab, the plan as a page, its rows a thumb's height (F3.7), opened
 * as the popover is, at its step in progress. A plan task's link lands on it (F185.6): the plan
 * opens, the popover off a phone and the Plan tab on one, its step's row at its middle, flashed
 * (F185.7); a plan note's on a step, its step's notes shown, the note at the middle, flashed; and
 * a link to what is gone from the plan opens the plan alone.
 */

import { useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { toMiddle } from '@/components/overlay/scroll-to';
import { ScrollBar } from '@/components/shared/scroll-bar';
import { showCurrentStep, StepRing, StepRow, StepsButton, stepsTooltip, type Step } from '@/components/shared/steps-button';
import { useFlashes } from '@/components/timeline/flash';
import { isOwnNote, noteKey, usePlanPlace, type PlanPlace } from '@/hooks/use-plan-place';
import type { ProjectHead } from '@/hooks/use-projects';
import { planStepMark } from '@/lib/utils/status-labels';

type Task = ProjectHead['tasks'][number];

const stepsOf = (tasks: Task[]): Step[] =>
  tasks.map((task) => ({ id: task.id, title: task.title, mark: planStepMark(task.status), notes: task.notes, link: task.link }));

/**
 * The plan's steps going to the place a landing put in the project's plan, its own note the head's
 * notes': the plan opened by `onOpen` and, a note under a step gone to, its step's notes shown; once
 * `open`, the row or the note at the middle of `list`, flashed.
 */
function usePlanGoTo(projectId: string, open: boolean, onOpen: () => void, list: RefObject<HTMLElement | null>) {
  const { place, reached } = usePlanPlace(projectId);
  const flashes = useFlashes();
  const goal = place !== null && !isOwnNote(place) ? place : null;
  // The place being gone to, and, where it is a note, the same until it is reached, its step's notes shown.
  const [seen, setSeen] = useState<PlanPlace | null>(null);
  const [noted, setNoted] = useState<PlanPlace | null>(null);
  if (goal !== seen) {
    setSeen(goal);
    setNoted(goal !== null && goal.note !== null ? goal : null);
    if (goal !== null) onOpen();
  }
  useLayoutEffect(() => {
    if (goal === null || !open) return;
    const at =
      goal.note !== null
        ? { key: noteKey(goal.note), selector: `[data-step-id="${CSS.escape(goal.step!)}"] [data-note-id="${CSS.escape(goal.note)}"]` }
        : goal.step !== null
          ? { key: goal.step, selector: `[data-step-id="${CSS.escape(goal.step)}"]` }
          : null;
    const target = at === null ? null : list.current!.querySelector(at.selector);
    if (target !== null) {
      toMiddle(list.current!, target);
      flashes.flash(at!.key);
    }
    reached(goal);
  });
  return { flashes, noted };
}

export function StepButton({ projectId, tasks }: { projectId: string; tasks: Task[] }) {
  const [open, setOpen] = useState(false);
  const body = useRef<HTMLElement | null>(null);
  const { flashes, noted } = usePlanGoTo(projectId, open, () => setOpen(true), body);
  return (
    <StepsButton
      steps={stepsOf(tasks)}
      name="The plan"
      anchorClassName="step-anchor"
      testId="project.step"
      popoverTestId="project.plan"
      open={open}
      onOpenChange={setOpen}
      onOpened={(popover) => {
        body.current = popover;
      }}
      flashes={flashes}
      noted={noted}
    />
  );
}

/** The phone head's donut, with neither the step button's chrome nor the step's name: a tap shows the Plan tab. */
export function PlanDonut({ tasks, onShow }: { tasks: Task[]; onShow: () => void }) {
  const steps = stepsOf(tasks);
  const done = steps.filter((step) => step.mark === 'done').length;
  const going = steps.filter((step) => step.mark === 'now');
  const tooltip = stepsTooltip(done, steps.length, going.map((step) => step.title));
  return (
    <button type="button" className="head-ring" title={tooltip} aria-label={`The plan: ${tooltip}`} onClick={onShow} data-testid="project.donut">
      <StepRing done={done} now={going.length} total={steps.length} testId="project.step.ring" />
    </button>
  );
}

/** The Plan tab on the phone: the popover's heading and steps as a page, "No steps yet." while it has none. */
export function PlanPage({ projectId, tasks }: { projectId: string; tasks: Task[] }) {
  const steps = stepsOf(tasks);
  const done = steps.filter((step) => step.mark === 'done').length;
  const page = useRef<HTMLElement>(null);
  useLayoutEffect(() => showCurrentStep(page.current!), []);
  const { flashes, noted } = usePlanGoTo(projectId, true, () => undefined, page);
  return (
    <div className="plan-frame">
      <section ref={page} className="plan-page scroll-view" aria-label="The plan" data-testid="project.plan-page">
        <h2 data-testid="project.plan-page.heading">{`The plan${steps.length > 0 ? ` · ${done} of ${steps.length} done` : ''}`}</h2>
        {steps.length > 0 ? (
          <ol>
            {steps.map((step) => (
              <StepRow key={step.id} step={step} testId="project.plan.step" flashes={flashes} noted={noted?.step === step.id ? noted : null} />
            ))}
          </ol>
        ) : (
          <p className="none" data-testid="project.plan-page.none">
            No steps yet.
          </p>
        )}
      </section>
      <ScrollBar view={page} testId="project.plan-page.scrollbar" />
    </div>
  );
}
