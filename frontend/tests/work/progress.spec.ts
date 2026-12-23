/**
 * A work item's progress (F145.2, F145.3, F145.4): the steps its run publishes, through
 * `set_progress` while its turn runs, shown in the row under its line as the progress button, the
 * plan's donut and the first active step's label, ", …" when more are active, else read as the
 * plan's step button reads; its popover, 320 px wide with its steps 4 px apart, lists the steps in
 * order, done ones ticked, active ones as the plan's step in progress (F3.8), how many are done in
 * its heading, no notes, a step's why on a line of its own close
 * under its label, a size down and muted, and nowhere else on the tile, and closes on an outside
 * click or Esc. A change moves the button and an open popover through the live event, with no read of the
 * timeline's own; an emptied list takes the button away. It shows on every open item that
 * published a list, stopped, held, failed or halted at its turn's end, beside Resume where it has
 * one, goes with the row while Stop asks, and the done line never has it. At the timeline's end
 * its popover opens above it; on a phone it keeps its label. With the whys' taller rows it still
 * fits and still opens at the step in progress, and on a phone a long why wraps within it. Its
 * donut and its step's capitals stand at the button's middle, as the head's step button's do, on a
 * phone too (W9).
 */

import type { Locator } from '@playwright/test';
import { rawTurn } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';
import { expectInProgress, scrolled, stepLook, underMiddle } from '../support/steps';

type State = 'pending' | 'active' | 'done';

const step = (code: string, state?: State, why?: string) => ({ code, label: `Step ${code}`, state, ...(why === undefined ? {} : { why }) });

const HALT_FILE = '/work/.quota-limit-halt-requested';

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A project, signed in as its member, and a work item running in it. */
async function running({ people, projects }: Fixtures, { paused = false } = {}): Promise<{ project: string; work: string }> {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Progress'), members: [me.handle!], paused });
  const work = await projects.startWork(project, { title: 'Running slice 034', brief: 'Run the slice.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  return { project, work };
}

/** The donut's parts, in order. */
async function ringParts(ring: Locator): Promise<(string | null)[]> {
  return ring.locator('circle').evaluateAll((circles) => circles.map((circle) => circle.getAttribute('class')));
}

/**
 * Where a steps button's donut and the capitals of its step's name stand under the button's middle,
 * in pixels, negative above it: the capitals' middle is half a capital's height over the name's
 * baseline.
 */
async function offMiddle(button: Locator): Promise<{ ring: number; capitals: number }> {
  return button.evaluate((element) => {
    const box = element.getBoundingClientRect();
    const middle = (box.top + box.bottom) / 2;
    const ring = element.querySelector('.plan-ring')!.getBoundingClientRect();
    const name = element.querySelector('.step-name')!;
    const probe = document.createElement('span');
    probe.style.cssText = 'display: inline-block; width: 0; height: 1cap;';
    name.append(probe);
    const capital = probe.getBoundingClientRect();
    probe.remove();
    return { ring: (ring.top + ring.bottom) / 2 - middle, capitals: (capital.top + capital.bottom) / 2 - middle };
  });
}

/**
 * How a step's why stands under its label: its top off the end of the label's first line, its left
 * off the label's, in pixels; its lines; its size and the label's; its weight and its colour.
 */
async function whyLook(stepRow: Locator) {
  return stepRow.evaluate((element) => {
    const title = element.querySelector('.step-title')!;
    const why = element.querySelector('.why')!;
    const [own, under] = [title.getBoundingClientRect(), why.getBoundingClientRect()];
    const [titleStyle, whyStyle] = [getComputedStyle(title), getComputedStyle(why)];
    // A line's height is the page's, which its zoom takes to the window's, the boxes'.
    const zoom = Number(getComputedStyle(document.documentElement).getPropertyValue('--zoom'));
    return {
      under: under.top - own.top - parseFloat(titleStyle.lineHeight) * zoom,
      left: under.left - own.left,
      lines: Math.round(under.height / (parseFloat(whyStyle.lineHeight) * zoom)),
      size: parseFloat(whyStyle.fontSize),
      labelSize: parseFloat(titleStyle.fontSize),
      weight: whyStyle.fontWeight,
      colour: whyStyle.color,
    };
  });
}

/** The test ids of the row's buttons, in order. */
async function rowButtons(row: Locator): Promise<(string | null)[]> {
  return row.locator('button').evaluateAll((buttons) => buttons.map((button) => button.getAttribute('data-testid')));
}

/** Resolves once the relay has recorded the result that ends the item's stopped turn: Resume is refused until then. */
async function turnEnded(projects: Projects, work: string): Promise<void> {
  await expect.poll(async () => (await projects.records(work)).records.at(-1)?.kind).toBe('result');
}

test.describe('The progress button', () => {
  test('shows once the run publishes its steps, the plan’s donut and the first active step, “, …” when more are, else as the plan’s button reads, moved through the live event alone, and goes once the list is emptied', { tag: '@core' }, async ({
    page,
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await expect(item.running).toBeVisible();
    await expect(item.row).toHaveCount(0);
    let reads = 0;
    page.on('request', (request) => {
      if (request.url().includes(`/api/projects/${project}/timeline`)) reads += 1;
    });

    expect(await projects.setProgress(work, [step('a', 'done'), step('b', 'active'), step('c')])).toEqual([
      { code: 'a', label: 'Step a', state: 'done', why: null },
      { code: 'b', label: 'Step b', state: 'active', why: null },
      { code: 'c', label: 'Step c', state: 'pending', why: null },
    ]);
    await expect(item.progress).toHaveText('Step b');
    await expect(item.row).toHaveText('Step b');
    await expect.poll(() => ringParts(item.progressRing)).toEqual(['done', 'now', 'rest']);
    await expect(item.progress).toHaveAttribute('title', '1 of 3 steps done · in progress: Step b');
    await expect(item.progress).toHaveAttribute('aria-expanded', 'false');

    const cases: [ReturnType<typeof step>[], string, string[]][] = [
      [[step('a', 'done'), step('b', 'active'), step('c', 'active')], 'Step b, …', ['done', 'now']],
      [[step('a', 'pending'), step('b', 'pending')], 'Not started', ['rest']],
      [[step('a', 'done'), step('b', 'pending')], '1 of 2 done', ['done', 'rest']],
      [[step('a', 'done'), step('b', 'done')], 'All steps done', ['done']],
    ];
    for (const [steps, reading, parts] of cases) {
      await projects.setProgress(work, steps);
      await expect(item.progress).toHaveText(reading);
      await expect.poll(() => ringParts(item.progressRing)).toEqual(parts);
    }

    await projects.setProgress(work, []);
    await expect(item.progress).toHaveCount(0);
    await expect(item.row).toHaveCount(0);
    expect(reads).toBe(0);
  });

  test('holds its donut and its step’s capitals at its middle, as the head’s step button does', async ({
    people,
    projects,
    timeline,
    projectHead,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({
      name: makeUnique('Progress'),
      members: [me.handle!],
      tasks: [{ id: 'a', title: 'Plan the Port', status: 'in_progress', notes: [] }],
    });
    const work = await projects.startWork(project, { title: 'Running slice 034', brief: 'Run the slice.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await projects.setProgress(work, [step('a', 'done'), { code: 'b', label: 'P5 · Cancel: a Person ends a run', state: 'active' }]);
    await expect(item.progressName).toHaveText('P5 · Cancel: a Person ends a run');

    const tile = await offMiddle(item.progress);
    expect(Math.abs(tile.ring)).toBeLessThanOrEqual(0.5);
    expect(Math.abs(tile.capitals)).toBeLessThanOrEqual(0.5);
    const head = await offMiddle(projectHead.step);
    expect(Math.abs(head.ring)).toBeLessThanOrEqual(0.5);
    expect(Math.abs(head.capitals)).toBeLessThanOrEqual(0.5);
    // The donut is on the capitals, in both.
    expect(Math.abs(tile.ring - tile.capitals)).toBeLessThanOrEqual(0.5);
    expect(Math.abs(head.ring - head.capitals)).toBeLessThanOrEqual(0.5);
  });

  test('stays in the row while Stop asks; stays on the stopped item beside Resume and Close, on its held start and on the run resumed', async ({
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await projects.setProgress(work, [step('a', 'done'), step('b', 'active')]);
    await expect(item.progress).toHaveText('Step b');

    await item.stop.click();
    await expect(item.stopAsk.root).toBeVisible();
    await expect(item.progress).toHaveText('Step b');
    await item.stopAsk.cancel.click();
    await expect(item.progress).toHaveText('Step b');

    await item.stop.click();
    await item.stopAsk.yes.click();
    await expect(item.line).toHaveAttribute('data-state', 'stopped');
    await expect(item.resume).toBeVisible();
    expect(await rowButtons(item.row)).toEqual(['timeline.work.progress', 'timeline.work.resume', 'timeline.work.close']);

    await turnEnded(projects, work);
    await projects.transition(project, 'paused');
    await item.resume.click();
    await expect(item.line).toHaveAttribute('data-state', 'held');
    await expect(item.stop).toBeVisible();
    await expect(item.row).toHaveText('Step b');

    await projects.transition(project, 'resumed');
    await expect(item.running).toBeVisible();
    await expect(item.progress).toHaveText('Step b');
    expect((await projects.work(project, work)).progress).toEqual([
      { code: 'a', label: 'Step a', state: 'done', why: null },
      { code: 'b', label: 'Step b', state: 'active', why: null },
    ]);
  });

  test('stays on a turn ended in error, beside Resume and Close', async ({ people, projects, controller, timeline, deploymentSse }) => {
    const { project, work } = await running({ people, projects });
    const environment = await projects.environment(project, work);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await projects.setProgress(work, [step('a', 'active')]);
    await expect(item.progress).toHaveText('Step a');

    await controller.finish(environment.id, 'claude-1', 'error', 'The model is overloaded.');
    await expect(item.line).toHaveAttribute('data-state', 'failed');
    expect(await rowButtons(item.row)).toEqual(['timeline.work.progress', 'timeline.work.resume', 'timeline.work.close']);
    await expect(item.progress).toHaveText('Step a');
  });

  test('stays on a run halted at its turn’s end, alone in the row, and the done line has none', async ({
    people,
    projects,
    controller,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    const environment = await projects.environment(project, work);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    const item = tile.work;
    // The turn's lines played: its conversation, which the nudge goes on.
    await controller.play(environment.id, 'claude-1', rawTurn('turn_text'));
    await projects.setProgress(work, [step('a', 'done'), step('b', 'active')]);
    await expect(item.progress).toHaveText('Step b');

    await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
    await expect.poll(() => controller.fileText(environment.id, HALT_FILE)).toBe('');
    await controller.finish(environment.id, 'claude-1', 'success', 'halted: before step b');
    await expect(item.cue).toHaveText('Halted at the week’s limit');
    await expect(tile.root).toHaveAttribute('data-state', 'open');
    expect(await rowButtons(item.row)).toEqual(['timeline.work.progress']);
    await expect(item.progress).toHaveText('Step b');

    await controller.usage({ seven_day: 0.5, five_hour: 0.1 });
    await expect(item.running).toBeVisible();
    await expect(item.progress).toHaveText('Step b');
    await controller.finish(environment.id, 'claude-1');
    await expect(tile.root).toHaveAttribute('data-state', 'done');
    await expect(item.progress).toHaveCount(0);
    await expect(item.row).toHaveCount(0);
  });
});

test.describe('Its popover', () => {
  test('lists the steps in order, done ones ticked, active ones their mark half-filled and their title in the text’s colour, not bold, on no tint, how many are done in its heading, no notes; 320 px wide, its steps 4 px apart; moves while open; closes on Esc and on an outside click', async ({
    page,
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    const item = tile.work;
    await projects.setProgress(work, [step('a', 'done'), step('b', 'active'), step('c'), step('d', 'active')]);
    await expect(item.steps.root).toHaveCount(0);

    await item.progress.click();
    await expect(item.steps.root).toBeVisible();
    await expect(item.steps.root).toHaveAccessibleName('Progress');
    await expect(item.progress).toHaveAttribute('aria-expanded', 'true');
    await expect(item.steps.heading).toHaveText('Progress · 1 of 4 done');
    await expect(item.steps.items).toHaveText(['Step a', 'Step b', 'Step c', 'Step d']);
    expect(await item.steps.items.evaluateAll((steps) => steps.map((element) => element.dataset.state))).toEqual(['done', 'now', 'pending', 'now']);
    await expect(item.steps.items.nth(0).locator('.mark svg')).toHaveCount(1);
    await expect(item.steps.items.locator('.mark svg')).toHaveCount(1);
    await expect(item.steps.items.nth(1).locator('.mark')).toHaveAccessibleName('In progress');
    await expect(item.steps.items.nth(2).locator('.mark')).toHaveAccessibleName('Not started');
    await expect(item.steps.root.getByTestId('timeline.work.steps.step.notes-button')).toHaveCount(0);
    for (const index of [1, 3]) await expectInProgress(page, item.steps.items.nth(index));
    // Every step's check is ringed in the primary colour, the done one's fill, one not started among them.
    const [done, pending] = [await stepLook(item.steps.items.nth(0)), await stepLook(item.steps.items.nth(2))];
    expect(pending).toEqual({ ...done, fill: 'rgba(0, 0, 0, 0)' });
    expect(done.border).toBe(done.fill);
    expect(done.half).toBeNull();
    // Its own size, not the plan popover's (F3.8).
    expect((await item.steps.root.boundingBox())!.width).toBe(320);
    for (const side of ['padding-top', 'padding-bottom']) await expect(item.steps.items.nth(1)).toHaveCSS(side, '4px');

    // A step added where the work grew, a round a step of its own.
    await projects.setProgress(work, [step('a', 'done'), step('b', 'done'), step('d', 'active'), step('b-2')]);
    await expect(item.steps.heading).toHaveText('Progress · 2 of 4 done');
    await expect(item.steps.items).toHaveText(['Step a', 'Step b', 'Step d', 'Step b-2']);
    await expect(item.progress).toHaveText('Step d');

    await page.keyboard.press('Escape');
    await expect(item.steps.root).toHaveCount(0);
    await item.progress.click();
    await expect(item.steps.root).toBeVisible();
    // A press in the timeline's corner, outside the card, clear of the list divider over its left edge.
    await timeline.root.click({ position: { x: 24, y: 4 } });
    await expect(item.steps.root).toHaveCount(0);

    await item.progress.click();
    await expect(item.steps.root).toBeVisible();
    await projects.setProgress(work, []);
    await expect(item.progress).toHaveCount(0);
    await expect(item.steps.root).toHaveCount(0);
  });

  test('carries a step’s why on a line of its own close under its label, a size down and muted, moved through the live event; the button, its title and the rest of the tile never show it', async ({
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    const item = tile.work;
    const why = 'The review found the downgrade left the column';
    expect(await projects.setProgress(work, [step('a', 'done'), step('b', 'done'), step('b-2', 'active', why), step('c')])).toEqual([
      { code: 'a', label: 'Step a', state: 'done', why: null },
      { code: 'b', label: 'Step b', state: 'done', why: null },
      { code: 'b-2', label: 'Step b-2', state: 'active', why },
      { code: 'c', label: 'Step c', state: 'pending', why: null },
    ]);
    await expect(item.progress).toHaveText('Step b-2');
    await expect(item.progress).toHaveAttribute('title', '2 of 4 steps done · in progress: Step b-2');
    await expect(tile.root).not.toContainText(why);

    await item.progress.click();
    await expect(item.steps.whys).toHaveText([why]);
    await expect(item.steps.items.nth(2).getByTestId('timeline.work.steps.step.why')).toHaveText(why);
    const look = await whyLook(item.steps.items.nth(2));
    expect(look.under).toBeLessThanOrEqual(0.5);
    expect(look.under).toBeGreaterThanOrEqual(-2);
    expect(Math.abs(look.left)).toBeLessThanOrEqual(0.5);
    // A size down: the heading's, under the label's.
    expect(look.size).toBeLessThan(look.labelSize);
    expect(look.size).toBe(await item.steps.heading.evaluate((element) => parseFloat(getComputedStyle(element).fontSize)));
    // Muted, as a step not started is, under the step in progress's label in the text's colour.
    expect(look.colour).toBe(await item.steps.items.nth(3).evaluate((element) => getComputedStyle(element).color));
    expect(look.colour).not.toBe(await item.steps.items.nth(2).evaluate((element) => getComputedStyle(element).color));
    expect(look.weight).toBe('400');
    await expect(item.progress).toHaveText('Step b-2');
    await expect(tile.work.line).not.toContainText(why);

    // A why's change alone moves the open popover; a step sent without one has none.
    const next = 'The second review still found the downgrade wrong';
    await projects.setProgress(work, [step('a', 'done'), step('b', 'done'), step('b-2', 'active', next), step('c')]);
    await expect(item.steps.whys).toHaveText([next]);
    await projects.setProgress(work, [step('a', 'done'), step('b', 'done'), step('b-2', 'active'), step('c')]);
    await expect(item.steps.whys).toHaveCount(0);
    await expect(item.steps.items).toHaveText(['Step a', 'Step b', 'Step b-2', 'Step c']);
  });

  test('with whys under its steps, still opens with its active step at its middle, fits within the timeline and scrolls past it', async ({
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    const code = (index: number) => String(index + 1).padStart(2, '0');
    // Sixty steps, a why on every third, the active one's among them.
    await projects.setProgress(
      work,
      Array.from({ length: 60 }, (_, index) =>
        step(code(index), index < 30 ? 'done' : index === 30 ? 'active' : 'pending', index % 3 === 0 ? `Round ${index}: the review before it found more` : undefined),
      ),
    );
    await expect(item.progress).toHaveText('Step 31');
    await item.progress.click();
    await expect(item.steps.items).toHaveCount(60);
    await expect(item.steps.whys).toHaveCount(20);

    expect(Math.abs(await underMiddle(item.steps.body, item.steps.items.nth(30)))).toBeLessThanOrEqual(1);
    expect((await scrolled(item.steps.body)).furthest).toBeGreaterThan(600);
    const [feed, pop] = await Promise.all([timeline.root, item.steps.root].map(async (locator) => (await locator.boundingBox())!));
    expect(pop.y).toBeGreaterThanOrEqual(feed.y);
    expect(pop.y + pop.height).toBeLessThanOrEqual(feed.y + feed.height);
  });

  test('opens with its first active step, or with none its first not started, at its middle; a step near the list’s end stays at that end', async ({
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    const code = (index: number) => String(index + 1).padStart(2, '0');
    // Sixty steps: those before `done` done, those of `active` active.
    const opened = async (done: number, active: number[]) => {
      await projects.setProgress(
        work,
        Array.from({ length: 60 }, (_, index) => step(code(index), active.includes(index) ? 'active' : index < done ? 'done' : 'pending')),
      );
      await expect(item.progress).toHaveAttribute('title', new RegExp(`^${done - active.filter((index) => index < done).length} of 60 steps done`));
      await item.progress.click();
      await expect(item.steps.items).toHaveCount(60);
      return scrolled(item.steps.body);
    };
    const shut = async () => {
      await item.progress.click();
      await expect(item.steps.root).toHaveCount(0);
    };

    let place = await opened(40, [30, 50]);
    expect(place.furthest).toBeGreaterThan(600);
    expect(Math.abs(await underMiddle(item.steps.body, item.steps.items.nth(30)))).toBeLessThanOrEqual(1);
    await shut();

    place = await opened(25, []);
    expect(Math.abs(await underMiddle(item.steps.body, item.steps.items.nth(25)))).toBeLessThanOrEqual(1);
    await shut();

    place = await opened(58, [58]);
    expect(Math.abs(place.top - place.furthest)).toBeLessThanOrEqual(1);
  });

  test('at the timeline’s end, opens above its button, within the timeline', async ({ people, projects, timeline, deploymentSse }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Progress'), members: [me.handle!] });
    // Enough above the item that the timeline, opened at its end, has it at the view's foot.
    for (let index = 0; index < 10; index += 1) {
      await projects.place(project, { kind: 'notice', title: `Notice ${index + 1}`, text: 'A notice that takes\n\na few lines.\n' });
    }
    const work = await projects.startWork(project, { title: 'Running slice 034', brief: 'Run the slice.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await projects.setProgress(
      work,
      Array.from({ length: 10 }, (_, index) => step(`s${index}`, index === 0 ? 'active' : 'pending')),
    );
    await item.progress.click();
    await expect(item.steps.items).toHaveCount(10);

    const [feed, button, pop] = await Promise.all([timeline.root, item.progress, item.steps.root].map(async (locator) => (await locator.boundingBox())!));
    expect(pop.y + pop.height).toBeLessThanOrEqual(button.y);
    expect(pop.y).toBeGreaterThanOrEqual(feed.y);
    expect(await item.steps.body.evaluate((element) => element.scrollHeight <= element.clientHeight)).toBe(true);
  });
});

test.describe('On the phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('the progress button keeps its label beside the donut, both at its middle, and its popover stays within the window', async ({
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    const item = tile.work;
    await projects.setProgress(work, [step('a', 'done'), step('review-2', 'active')]);

    await expect(item.progressRing).toBeVisible();
    await expect(item.progressName).toBeVisible();
    await expect(item.progressName).toHaveText('Step review-2');
    const [card, button] = await Promise.all([tile.root, item.progress].map(async (locator) => (await locator.boundingBox())!));
    expect(button.x).toBeGreaterThanOrEqual(card.x);
    expect(button.x + button.width).toBeLessThanOrEqual(card.x + card.width);
    const off = await offMiddle(item.progress);
    expect(Math.abs(off.ring)).toBeLessThanOrEqual(0.5);
    expect(Math.abs(off.capitals)).toBeLessThanOrEqual(0.5);

    await item.progress.tap();
    const pop = (await item.steps.root.boundingBox())!;
    expect(pop.x).toBeGreaterThanOrEqual(0);
    expect(pop.x + pop.width).toBeLessThanOrEqual(390);
  });

  test('a step’s why stands under its label, a long one, a long path in it too, wrapping within the popover, the button keeping the label alone', async ({
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    const item = tile.work;
    // Up to 120 characters, a path in full among them, which has no place to break but within a word.
    const why = 'The review found the downgrade left the column behind in backend/alembic/versions/0042_add_halt_file_column_to_usage.py';
    expect(why).toHaveLength(119);
    await projects.setProgress(work, [step('a', 'done'), step('review-2', 'active', why)]);
    await expect(item.progressName).toHaveText('Step review-2');
    await expect(tile.root).not.toContainText(why);

    await item.progress.tap();
    await expect(item.steps.whys).toHaveText([why]);
    const look = await whyLook(item.steps.items.nth(1));
    expect(look.under).toBeLessThanOrEqual(0.5);
    expect(look.under).toBeGreaterThanOrEqual(-2);
    expect(Math.abs(look.left)).toBeLessThanOrEqual(0.5);
    expect(look.lines).toBeGreaterThan(1);
    expect(look.size).toBeLessThan(look.labelSize);
    const [pop, under] = await Promise.all([item.steps.root, item.steps.whys].map(async (locator) => (await locator.boundingBox())!));
    expect(pop.x).toBeGreaterThanOrEqual(0);
    expect(pop.x + pop.width).toBeLessThanOrEqual(390);
    expect(pop.y).toBeGreaterThanOrEqual(0);
    expect(pop.y + pop.height).toBeLessThanOrEqual(844);
    expect(under.x + under.width).toBeLessThanOrEqual(pop.x + pop.width);
    expect(await item.steps.body.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  });
});
