/**
 * The step button (F2.2) and the plan it opens (F3.1): the plan's steps behind the steps' button,
 * a step's open notes under it once it is pressed, several steps open at once, kept open until
 * another project opens (F3.6, `use-open-steps.ts`). On the phone the head's donut alone stands for
 * the button, a tap on it showing the Plan tab, the plan as a page, its rows a thumb's height
 * (F3.7), opened as the popover is, at its step in progress. A plan task's link lands on it
 * (F185.6): the plan opens, the popover off a phone and the Plan tab on one, its step's row at its
 * middle, flashed (F185.7); a plan note's on a step, its step opened among those open, the note at the middle,
 * flashed; and a link to what is gone from the plan opens the plan alone. In a page that is hidden the plan
 * goes to its step in progress, and then to where a link lands, as the page is shown.
 */

import { useCallback, useLayoutEffect, useRef, useState } from 'react';
import { onceSized, ScrollBar } from 'pilot-ui';
import { toMiddle } from '@/components/overlay/scroll-to';
import { showCurrentStep, StepRing, StepRow, StepsButton, stepsTooltip, type Step } from '@/components/shared/steps-button';
import { useFlashes } from '@/components/timeline/flash';
import { useOpenSteps, type OpenSteps } from '@/hooks/use-open-steps';
import { isOwnNote, noteKey, usePlanPlace, type PlanPlace } from '@/hooks/use-plan-place';
import { usePopoverBody, type OnceMeasured } from '@/hooks/use-popover-body';
import type { ProjectHead } from '@/hooks/use-projects';
import { planStepMark, type StepMark } from '@/lib/utils/status-labels';

type Task = ProjectHead['tasks'][number];

const stepsOf = (tasks: Task[], opened: OpenSteps): Step[] =>
  tasks.map(({ id, title, status, notes, link }) => ({
    id,
    title,
    mark: planStepMark(status),
    notes: notes.length > 0 ? { list: notes, shown: opened.steps.has(id), onPress: () => opened.toggle(id) } : null,
    link,
  }));

/**
 * The plan's steps going to the place a landing put in the project's plan, its own note the head's
 * notes': the plan opened by `onOpen` and, a note under a step gone to, its step among the `opened`;
 * once `open`, and its list can be measured, `onceMeasured`, the row or the note at the list's middle, flashed.
 */
function usePlanGoTo(projectId: string, opened: OpenSteps, open: boolean, onOpen: () => void, onceMeasured: OnceMeasured) {
  const { place, reached } = usePlanPlace(projectId);
  const flashes = useFlashes();
  const goal = place !== null && !isOwnNote(place) ? place : null;
  const [seen, setSeen] = useState<PlanPlace | null>(null);
  if (goal !== seen) {
    setSeen(goal);
    if (goal !== null) onOpen();
  }
  useLayoutEffect(() => {
    if (goal === null || !open) return undefined;
    if (goal.note !== null && !opened.steps.has(goal.step!)) {
      // The note is drawn, and gone to, once its step is open.
      opened.show(goal.step!);
      return undefined;
    }
    const at =
      goal.note !== null
        ? { key: noteKey(goal.note), selector: `[data-step-id="${CSS.escape(goal.step!)}"] [data-note-id="${CSS.escape(goal.note)}"]` }
        : goal.step !== null
          ? { key: goal.step, selector: `[data-step-id="${CSS.escape(goal.step)}"]` }
          : null;
    return onceMeasured((list) => {
      const target = at === null ? null : list.querySelector(at.selector);
      if (target !== null) {
        toMiddle(list, target);
        flashes.flash(at!.key);
      }
      reached(goal);
    });
  });
  return flashes;
}

export function StepButton({ projectId, tasks }: { projectId: string; tasks: Task[] }) {
  const [open, setOpen] = useState(false);
  const { onOpened, onceOpened } = usePopoverBody(open);
  const opened = useOpenSteps(projectId);
  const flashes = usePlanGoTo(projectId, opened, open, () => setOpen(true), onceOpened);
  return (
    <StepsButton
      steps={stepsOf(tasks, opened)}
      name="The plan"
      anchorClassName="step-anchor"
      testId="project.step"
      popoverTestId="project.plan"
      open={open}
      onOpenChange={setOpen}
      onOpened={onOpened}
      flashes={flashes}
    />
  );
}

/** The phone head's donut, with neither the step button's chrome nor the step's name: a tap shows the Plan tab. */
export function PlanDonut({ tasks, onShow }: { tasks: Task[]; onShow: () => void }) {
  const at = (mark: StepMark) => tasks.filter((task) => planStepMark(task.status) === mark);
  const done = at('done').length;
  const going = at('now');
  const tooltip = stepsTooltip(done, tasks.length, going.map((task) => task.title));
  return (
    <button type="button" className="head-ring" title={tooltip} aria-label={`The plan: ${tooltip}`} onClick={onShow} data-testid="project.donut">
      <StepRing done={done} now={going.length} total={tasks.length} testId="project.step.ring" />
    </button>
  );
}

/** The Plan tab on the phone: the popover's heading and steps as a page, "No steps yet." while it has none. */
export function PlanPage({ projectId, tasks }: { projectId: string; tasks: Task[] }) {
  const opened = useOpenSteps(projectId);
  const steps = stepsOf(tasks, opened);
  const done = steps.filter((step) => step.mark === 'done').length;
  const page = useRef<HTMLElement>(null);
  useLayoutEffect(() => onceSized(page.current!, () => showCurrentStep(page.current!)), []);
  const onceMeasured: OnceMeasured = useCallback((then) => onceSized(page.current!, () => then(page.current!)), []);
  const flashes = usePlanGoTo(projectId, opened, true, () => undefined, onceMeasured);
  return (
    <div className="plan-frame">
      <section ref={page} className="plan-page scroll-view" aria-label="The plan" data-testid="project.plan-page">
        <h2 data-testid="project.plan-page.heading">{`The plan${steps.length > 0 ? ` · ${done} of ${steps.length} done` : ''}`}</h2>
        {steps.length > 0 ? (
          <ol>
            {steps.map((step) => (
              <StepRow key={step.id} step={step} testId="project.plan.step" flashes={flashes} />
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
