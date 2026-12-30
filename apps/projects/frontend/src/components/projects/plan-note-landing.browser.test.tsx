/**
 * Where a link to a step's note lands in the plan's popover (F3.6, F185.6): the popover opened, the
 * note's step opened among those standing open, the note at the middle of the list, flashed; a press
 * on that step closes it as any other, and the link followed again opens it again. In a page that is
 * hidden a link to a step, to its note or to one of the plan's own notes lands so as the page is shown,
 * on a phone's plan page too. That a press on the link goes there, by its address, each time, is
 * tests/projects/landing.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { NotesButton } from '@/components/projects/plan-notes';
import { PlanPage, StepButton } from '@/components/projects/plan-popover';
import { goToPlan } from '@/hooks/use-plan-place';
import { scrolled, underMiddle } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { endFlash } from '@/testing/feed';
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

describe('In a page hidden and shown again', () => {
  const NOTES = Array.from({ length: 30 }, (_, index) => planNote(`n${index + 1}`, { content: 'It rains by the lake. '.repeat(6) }));
  const frames = () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));

  /** The three places a landing scrolls, each by the box that scrolls and what stands in it. */
  const places = {
    plan: async (project: string) => {
      const plan = () => (
        <header className="feed-head">
          <div className="grow" />
          <StepButton projectId={project} tasks={STEPS} />
        </header>
      );
      const screen = await mount(plan());
      return { screen, redraw: () => screen.rerender(plan()), body: screen.getByTestId('project.plan.body'), button: screen.getByTestId('project.step') };
    },
    notes: async (project: string) => {
      const notes = () => (
        <header className="feed-head">
          <div className="grow" />
          <NotesButton projectId={project} notes={NOTES} />
        </header>
      );
      const screen = await mount(notes());
      return { screen, redraw: () => screen.rerender(notes()), body: screen.getByTestId('project.notes.body'), button: screen.getByTestId('project.notes.button') };
    },
    page: async (project: string) => {
      const plan = () => (
        <div className="project-main h-window">
          <div className="phone-page" data-tab="plan">
            <PlanPage projectId={project} tasks={STEPS} />
          </div>
        </div>
      );
      const screen = await mount(plan());
      return { screen, redraw: () => screen.rerender(plan()), body: screen.getByTestId('project.plan-page') };
    },
  };
  const within = (body: Locator) => ({
    step: (id: string) => body.css(`[data-step-id="${id}"]`),
    note: (id: string) => body.css(`[data-note-id="${id}"]`),
    flashing: () => body.css('.flash').elements().map((each) => each.getAttribute('data-step-id') ?? each.getAttribute('data-note-id')),
  });
  /** That `thing`, the step or the note `id`, stands at the middle of `body` as the page has just been shown, and flashes, alone; the flash is ended. */
  const landed = async (body: Locator, thing: 'step' | 'note', id: string) => {
    const { flashing, ...of } = within(body);
    expect(Math.abs(underMiddle(body, of[thing](id)))).toBeLessThanOrEqual(1);
    await expect.poll(flashing).not.toEqual([]);
    expect(flashing()).toEqual([id]);
    endFlash(of[thing](id));
    await expect.poll(flashing).toEqual([]);
  };

  test('the plan opens at the step or at its note as the page is shown, the last of two places alone, whether or not it was open before', async () => {
    const project = own('camping');
    const { redraw, body, button } = await places.plan(project);
    const { step } = within(body);
    await hidePage();
    for (const id of ['t40', 't30']) {
      goToPlan(project, { step: id, note: null });
      await redraw();
    }
    await showPage();
    await landed(body, 'step', 't30');

    // Closed, and opened at a step's note, which stands under it once the step is open.
    await userEvent.keyboard('{Escape}');
    await expect.element(body).not.toBeInTheDocument();
    await hidePage();
    goToPlan(project, { step: 't25', note: 'pegs' });
    await redraw();
    await showPage();
    await landed(body, 'note', 'pegs');

    // It stands open already.
    await hidePage();
    goToPlan(project, { step: 't20', note: null });
    await redraw();
    await showPage();
    await landed(body, 'step', 't20');

    // Once: opened by its button it is at its step in progress.
    await hidePage();
    await showPage();
    await button!.click();
    await expect.element(body).not.toBeInTheDocument();
    await button!.click();
    await expect.element(step('t1')).toBeInViewport();
    expect(scrolled(body).top).toBe(0);
  });

  test.each([
    { what: 'a link to what is gone from the plan', then: { step: null, note: null } },
    { what: 'a link to a step, and another after it to one of the notes in the head,', then: { step: null, note: 'n5' } },
  ])('$what leaves the plan open at its step in progress as the page is shown', async ({ then }) => {
    const project = own('camping');
    const { body, redraw } = await places.plan(project);
    await hidePage();
    goToPlan(project, { step: 't30', note: null });
    await redraw();
    goToPlan(project, then);
    await redraw();
    await showPage();
    await expect.element(within(body).step('t1')).toBeInViewport();
    await frames();
    expect(within(body).flashing()).toEqual([]);
    expect(scrolled(body).top).toBe(0);
  });

  test('the notes open at the note as the page is shown, the last of two alone, whether or not they were open before', async () => {
    const project = own('camping');
    const { redraw, body, button } = await places.notes(project);
    await button!.click();
    await expect.element(body).toBeVisible();
    await button!.click();
    await expect.element(body).not.toBeInTheDocument();
    for (const [first, last] of [['n5', 'n20'], ['n25', 'n12']] as const) {
      await hidePage();
      for (const id of [first, last]) {
        goToPlan(project, { step: null, note: id });
        await redraw();
      }
      await showPage();
      await landed(body, 'note', last);
    }
  });

  test('a phone’s plan page is at its step in progress as the page is shown, or at the step a link lands on', async () => {
    await page.viewport(390, 844);
    const project = own('camping');
    const middle = STEPS.map((step, index) => ({ ...step, status: index === 24 ? ('in_progress' as const) : index < 24 ? ('done' as const) : ('pending' as const) }));
    await hidePage();
    const opened = await mount(
      <div className="project-main h-window">
        <div className="phone-page" data-tab="plan">
          <PlanPage projectId={project} tasks={middle} />
        </div>
      </div>,
    );
    const plan = opened.getByTestId('project.plan-page');
    await showPage();
    expect(Math.abs(underMiddle(plan, within(plan).step('t25')))).toBeLessThanOrEqual(1);
    await opened.unmount();

    await hidePage();
    goToPlan(project, { step: 't30', note: null });
    const { redraw, body } = await places.page(project);
    await showPage();
    await landed(body, 'step', 't30');

    await hidePage();
    goToPlan(project, { step: 't25', note: 'pegs' });
    await redraw();
    await showPage();
    await landed(body, 'note', 'pegs');

    body.element().scrollTo({ top: 0 });
    await hidePage();
    await redraw();
    await showPage();
    expect(scrolled(body).top).toBe(0);
  });
});
