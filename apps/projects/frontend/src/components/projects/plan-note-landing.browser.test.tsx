/**
 * Where a link to a step's note lands in the plan's popover (F3.6, F185.6): the popover opened, the
 * note's step opened among those standing open, the note at the middle of the list, flashed; a press
 * on that step closes it as any other, and the link followed again opens it again. That a press on the
 * link goes there, by its address, each time, is tests/projects/landing.spec.ts's.
 */

import { expect, test } from 'vitest';
import { StepButton } from '@/components/projects/plan-popover';
import { goToPlan } from '@/hooks/use-plan-place';
import { underMiddle } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';
import { planNote, planTask } from '@/testing/plan';

/** Fifty steps, the first and the 25th with a note: more than the popover shows at once, either way of the 25th. */
const STEPS = Array.from({ length: 50 }, (_, index) =>
  planTask(`t${index + 1}`, index === 0 ? 'in_progress' : 'pending', { notes: index === 0 ? [planNote('stove')] : index === 24 ? [planNote('pegs')] : [] }),
);

test('A link to a step’s note opens its step among those standing open, which a press then closes as any other, and followed again opens it again', async () => {
  const project = own('camping');
  const screen = await mount(
    <header className="feed-head">
      <div className="grow" />
      <StepButton projectId={project} tasks={STEPS} />
    </header>,
  );
  const [button, plan, body] = ['project.step', 'project.plan', 'project.plan.body'].map((testId) => screen.getByTestId(testId));
  const step = (index: number) => {
    const root = screen.getByTestId('project.plan.step').nth(index);
    return { root, notes: root.getByTestId('project.plan.step.notes') };
  };
  const [first, noted] = [step(0), step(24)];
  await button!.click();
  await first.root.click();
  await expect.element(first.notes).toBeVisible();
  await button!.click();
  await expect.element(plan!).not.toBeInTheDocument();

  const pegs = noted.notes.getByTestId('project.plan.step.notes.note');
  for (let press = 0; press < 2; press += 1) {
    goToPlan(project, { step: 't25', note: 'pegs' });
    await expect.element(pegs).toHaveClass('flash');
    expect(Math.abs(underMiddle(body!, pegs))).toBeLessThanOrEqual(1);
    await expect.element(first.notes).toBeVisible();
    await noted.root.click({ position: { x: 3, y: 3 } });
    await expect.element(noted.notes).not.toBeInTheDocument();
    await expect.element(first.notes).toBeVisible();
    await button!.click();
    await expect.element(plan!).not.toBeInTheDocument();
  }
});
