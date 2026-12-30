/**
 * A list of steps behind a button (F2.2, F3, F145.2, F145.3), as a project's head has its plan's
 * and a work item its run's: the donut of the steps done, in progress and the rest, the first step in
 * progress by name, both at the button's middle, and every one in progress in its tooltip; a step's
 * title links, inside the button too, where its ticket id is plain text. Its popover, a run's 320 px
 * wide with its steps 4 px apart, lists the steps in order, done ones ticked, every step in progress
 * its mark half-filled and its title in the text's colour (F3.8), how many are done in its heading;
 * a step's why on a line of its own close under its label, a size down and muted, and nowhere else.
 * It opens at its first step in progress, scrolls inside the window or the pane that scrolls it,
 * above its button where there is no room below it, and on a phone stays within the window, a long
 * why wrapping. What the plan makes of its tasks is plan-popover.browser.test.tsx's, a step's open
 * notes plan-steps.browser.test.tsx's and the plan's popover's own size plan-popover-size.browser.test.tsx's,
 * and the live event that moves a run's steps tests/work/progress.spec.ts's.
 */

import type { ReactNode } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { StepsButton, type Step } from '@/components/shared/steps-button';
import { linker } from '@/lib/links';
import type { StepMark } from '@/lib/utils/status-labels';
import { boxOf, scrolled, textsOf, underMiddle } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { mount } from '@/testing/mount';
import { inProgressLook, stepLook } from '@/testing/plan';

const PHONE = { width: 390, height: 844 };

const step = (id: string, mark: StepMark = 'pending', more: Partial<Step> = {}): Step => ({ id, title: `Step ${id}`, mark, ...more });
const code = (index: number) => String(index + 1).padStart(2, '0');

/** A run's steps, in the row under its work item's line, on a timeline as high as the window. */
function Progress({ steps, above = null }: { steps: Step[]; above?: ReactNode }) {
  return (
    <div className="feed scroll-view" style={{ height: '100vh' }} data-testid="feed">
      <div className="feed-inner">
        {above}
        <article className="item open" data-testid="item">
          <div className="item-actions">
            <StepsButton steps={steps} name="Progress" anchorClassName="progress-anchor" testId="steps" popoverTestId="list" />
          </div>
        </article>
      </div>
    </div>
  );
}

/** A plan's steps, in its project's head. */
function Plan({ steps }: { steps: Step[] }) {
  return (
    <header className="feed-head">
      <div className="head-row">
        <h1>Camping</h1>
        <div className="grow" />
      </div>
      <div className="head-row">
        <StepsButton steps={steps} name="The plan" anchorClassName="step-anchor" testId="steps" popoverTestId="list" />
      </div>
    </header>
  );
}

type Screen = Awaited<ReturnType<typeof mount>>;

const partsOf = (screen: Screen) => {
  const pop = screen.getByTestId('list');
  const rows = screen.getByTestId('list.step');
  return {
    button: screen.getByTestId('steps'),
    pop,
    body: screen.getByTestId('list.body'),
    heading: screen.getByTestId('list.heading'),
    rows,
    row: (index: number) => rows.nth(index),
    mark: (index: number) => rows.nth(index).css('.mark'),
    whys: screen.getByTestId('list.step.why'),
  };
};

const styleOf = (locator: Locator) => getComputedStyle(locator.element());
const zoom = () => Number(document.documentElement.style.getPropertyValue('--zoom'));

/**
 * Where the button's donut and the capitals of its step's name stand under its middle, in pixels,
 * negative above it: the capitals' middle is half a capital's height over the name's baseline.
 */
function offMiddle(button: Locator): { ring: number; capitals: number } {
  const box = boxOf(button);
  const middle = (box.top + box.bottom) / 2;
  const ring = boxOf(button.css('.plan-ring'));
  const probe = document.createElement('span');
  probe.style.cssText = 'display: inline-block; width: 0; height: 1cap;';
  button.css('.step-name').element().append(probe);
  const capital = probe.getBoundingClientRect();
  probe.remove();
  return { ring: (ring.top + ring.bottom) / 2 - middle, capitals: (capital.top + capital.bottom) / 2 - middle };
}

/**
 * How a step's why stands under its label: its top off the end of the label's first line, its left
 * off the label's, in pixels; its lines; its size and the label's; its weight and its colour.
 */
function whyLook(row: Locator) {
  const [title, why] = [row.css('.step-title'), row.css('.why')];
  const [own, under] = [boxOf(title), boxOf(why)];
  const [titleStyle, whyStyle] = [styleOf(title), styleOf(why)];
  // A line's height is the page's, which its zoom takes to the window's, the boxes'.
  return {
    under: under.top - own.top - parseFloat(titleStyle.lineHeight) * zoom(),
    left: under.left - own.left,
    lines: Math.round(under.height / (parseFloat(whyStyle.lineHeight) * zoom())),
    size: parseFloat(whyStyle.fontSize),
    labelSize: parseFloat(titleStyle.fontSize),
    weight: whyStyle.fontWeight,
    colour: whyStyle.color,
  };
}

describe('A button of steps', () => {
  test('gives way to its step’s name’s first letters, a step that came while the page was hidden to its own, not to nothing', async () => {
    const least = (screen: Screen) => (screen.css('.steps-anchor').element() as HTMLElement).style.minWidth;
    const steps = (title: string) => <Plan steps={[step('a', 'now', { title })]} />;
    const screen = await mount(steps('Go'));
    const short = least(screen);
    await screen.rerender(steps('Import the recipes of the last three years'));
    const long = least(screen);
    expect(parseFloat(long)).toBeGreaterThan(parseFloat(short));

    await screen.rerender(steps('Go'));
    expect(least(screen)).toBe(short);
    await hidePage();
    await screen.rerender(steps('Import the recipes of the last three years'));
    expect(least(screen)).toBe(short);
    await showPage();
    expect(least(screen)).toBe(long);
  });

  for (const [steps, parts, title] of [
    [
      [step('a', 'done'), step('b', 'now'), step('c'), step('d', 'now')],
      ['done', 'now', 'rest'],
      '1 of 4 steps done · in progress: Step b; Step d',
    ],
    [[step('a')], ['rest'], '0 of 1 steps done'],
  ] as const) {
    test(`draws its donut, steps done, then in progress, then the rest, and lists every step in progress on hover: “${title}”`, async () => {
      const screen = await mount(<Plan steps={[...steps]} />);
      const { button } = partsOf(screen);
      expect(button.css('.plan-ring circle').elements().map((circle) => circle.getAttribute('class'))).toEqual(parts);
      await expect.element(button).toHaveAttribute('title', title);
    });
  }

  const steps = [step('a', 'done'), step('b', 'now', { title: 'P5 · Cancel: a Person ends a run' })];
  for (const [where, ui, viewport] of [
    ['a work item’s row', <Progress steps={steps} />, null],
    ['a project’s head', <Plan steps={steps} />, null],
    ['a work item’s row on a phone', <Progress steps={steps} />, PHONE],
  ] as const) {
    test(`holds its donut and its step’s capitals at its middle, in ${where}`, async () => {
      if (viewport !== null) await page.viewport(viewport.width, viewport.height);
      const { button } = partsOf(await mount(ui));
      await expect.element(button.css('.step-name')).toHaveTextContent('P5 · Cancel: a Person ends a run');
      const off = offMiddle(button);
      expect(Math.abs(off.ring), 'the donut').toBeLessThanOrEqual(0.5);
      expect(Math.abs(off.capitals), 'the capitals').toBeLessThanOrEqual(0.5);
      expect(Math.abs(off.ring - off.capitals), 'the donut on the capitals').toBeLessThanOrEqual(0.5);
    });
  }

  test('a step’s title links: a span in the button, its ticket id plain text there, and a link in the popover', async () => {
    const link = linker({
      ticket_id_pattern: '[A-Z]+-\\d+',
      ticket_url_template: 'https://tracker.example.com/issue/{id}',
      environment_link_base_url: 'https://kubecoder.example.com',
      environments: [{ id: 'env-1', name: 'Lab-1' }],
    });
    const opens = 'https://kubecoder.example.com/environments/env-1/ssh/open';
    const open = vi.spyOn(window, 'open').mockReturnValue(null);
    const title = 'Port PL-7 to pvginkel/Example on Lab-1';
    const { button, pop } = partsOf(await mount(<Plan steps={[step('a', 'now', { title })]} />, { link }));

    await expect.element(button).toHaveTextContent(title);
    await expect.element(button.getByRole('link', { name: 'pvginkel/Example' })).toHaveAttribute('data-href', 'https://github.com/pvginkel/Example');
    // A tap meant for the button never opens the tracker.
    await expect.element(button.getByRole('link', { name: 'PL-7' })).not.toBeInTheDocument();
    const lab = button.getByRole('link', { name: 'Lab-1' });
    await expect.element(lab).toHaveAttribute('data-href', opens);
    await expect.element(lab).not.toHaveAttribute('href');
    // The span opens the environment, and not the plan.
    await lab.click();
    expect(open.mock.calls).toEqual([[opens, '_blank', 'noreferrer']]);
    await expect.element(pop).not.toBeInTheDocument();

    // Clicked beside the span, on the donut, the button opens the plan, whose step links all three.
    await button.css('.plan-ring').click();
    await expect.element(pop.getByRole('link', { name: 'pvginkel/Example' })).toHaveAttribute('href', 'https://github.com/pvginkel/Example');
    await expect.element(pop.getByRole('link', { name: 'PL-7' })).toHaveAttribute('href', 'https://tracker.example.com/issue/PL-7');
    await expect.element(pop.getByRole('link', { name: 'Lab-1' })).toHaveAttribute('href', opens);
  });
});

describe('Its popover', () => {
  test('lists the steps in order, done ones ticked, how many are done in its heading, no notes; moves while open; closes on Esc and on a press outside it', async () => {
    const screen = await mount(<Progress steps={[step('a', 'done'), step('b', 'now'), step('c'), step('d', 'now')]} />);
    const { button, pop, heading, rows, mark } = partsOf(screen);
    await expect.element(pop).not.toBeInTheDocument();
    await expect.element(button).toHaveAttribute('aria-expanded', 'false');

    await button.click();
    await expect.element(pop).toBeVisible();
    await expect.element(pop).toHaveAccessibleName('Progress');
    await expect.element(button).toHaveAttribute('aria-expanded', 'true');
    await expect.element(heading).toHaveTextContent('Progress · 1 of 4 done');
    expect(styleOf(heading).fontWeight).toBe('600');
    expect(textsOf(rows)).toEqual(['Step a', 'Step b', 'Step c', 'Step d']);
    expect(rows.elements().map((element) => (element as HTMLElement).dataset.state)).toEqual(['done', 'now', 'pending', 'now']);
    await expect.element(mark(0).css('svg')).toHaveLength(1);
    await expect.element(rows.css('.mark svg')).toHaveLength(1);
    await expect.element(mark(1)).toHaveAccessibleName('In progress');
    await expect.element(mark(2)).toHaveAccessibleName('Not started');
    await expect.element(screen.getByTestId('list.step.notes-button')).not.toBeInTheDocument();

    // A step added where the work grew, a round a step of its own.
    await screen.rerender(<Progress steps={[step('a', 'done'), step('b', 'done'), step('d', 'now'), step('b-2')]} />);
    await expect.element(heading).toHaveTextContent('Progress · 2 of 4 done');
    expect(textsOf(rows)).toEqual(['Step a', 'Step b', 'Step d', 'Step b-2']);
    await expect.element(button).toHaveTextContent('Step d');

    await userEvent.keyboard('{Escape}');
    await expect.element(pop).not.toBeInTheDocument();
    await button.click();
    await expect.element(pop).toBeVisible();
    // A press in the timeline's corner, outside the item.
    await screen.getByTestId('feed').click({ position: { x: 24, y: 4 } });
    await expect.element(pop).not.toBeInTheDocument();
  });

  test('draws every step in progress with its mark half-filled and its title in the text’s colour, not bold, on no tint, the others muted; a run’s is 320 px wide, its steps 4 px apart', async () => {
    const { button, pop, row } = partsOf(await mount(<Progress steps={[step('a', 'done'), step('b', 'now'), step('c'), step('d', 'now')]} />));
    await button.click();
    await expect.element(pop).toBeVisible();
    for (const index of [1, 3]) expect(stepLook(row(index)), `step ${index}`).toEqual(inProgressLook());
    // The others are muted on no tint, a step not started marked in their colour, unfilled.
    const primary = cssColour('hsl(var(--primary))');
    const muted = { colour: cssColour('hsl(var(--muted-foreground))'), weight: '400', background: 'rgba(0, 0, 0, 0)', border: primary, half: null };
    expect(stepLook(row(0))).toEqual({ ...muted, fill: primary });
    expect(stepLook(row(2))).toEqual({ ...muted, fill: 'rgba(0, 0, 0, 0)' });
    // Its own size, not the plan popover's (F3.8).
    expect(boxOf(pop).width).toBe(320);
    for (const side of ['paddingTop', 'paddingBottom'] as const) expect(styleOf(row(1))[side]).toBe('4px');
  });

  test('carries a step’s why on a line of its own close under its label, a size down and muted, and moves it; the button, its title and the rest of the item never show it', async () => {
    const why = 'The review found the downgrade left the column';
    const steps = (reason?: string) => [step('a', 'done'), step('b', 'done'), step('b-2', 'now', { why: reason ?? null }), step('c', 'pending', { why: null })];
    const screen = await mount(<Progress steps={steps(why)} />);
    const { button, heading, rows, row, whys } = partsOf(screen);
    const item = screen.getByTestId('item');
    await expect.element(button).toHaveTextContent('Step b-2');
    await expect.element(button).toHaveAttribute('title', '2 of 4 steps done · in progress: Step b-2');
    expect(item.element().textContent).not.toContain(why);

    await button.click();
    await expect.element(whys).toHaveLength(1);
    await expect.element(row(2).css('.why')).toHaveTextContent(why);
    const look = whyLook(row(2));
    expect(look.under).toBeLessThanOrEqual(0.5);
    expect(look.under).toBeGreaterThanOrEqual(-2);
    expect(Math.abs(look.left)).toBeLessThanOrEqual(0.5);
    // A size down: the heading's, under the label's.
    expect(look.size).toBeLessThan(look.labelSize);
    expect(look.size).toBe(parseFloat(styleOf(heading).fontSize));
    // Muted, as a step not started is, under the step in progress's label in the text's colour.
    expect(look.colour).toBe(styleOf(row(3)).color);
    expect(look.colour).not.toBe(styleOf(row(2)).color);
    expect(look.weight).toBe('400');
    await expect.element(button).toHaveTextContent('Step b-2');

    // A why's change alone moves the open popover; a step without one has none.
    const next = 'The second review still found the downgrade wrong';
    await screen.rerender(<Progress steps={steps(next)} />);
    await expect.element(whys).toHaveTextContent(next);
    await screen.rerender(<Progress steps={steps()} />);
    await expect.element(whys).not.toBeInTheDocument();
    expect(textsOf(rows)).toEqual(['Step a', 'Step b', 'Step b-2', 'Step c']);
  });

  test('scrolls inside the window', async () => {
    const { button, pop, body, row } = partsOf(await mount(<Plan steps={Array.from({ length: 40 }, (_, index) => step(`s${index}`))} />));
    await button.click();
    await expect.element(pop).toBeVisible();
    expect(boxOf(pop).bottom).toBeLessThanOrEqual(window.innerHeight);
    expect(scrolled(body).furthest).toBeGreaterThan(0);
    row(39).element().scrollIntoView({ block: 'nearest' });
    await expect.element(row(39)).toBeInViewport({ ratio: 1 });
  });

  test('with whys under its steps, still opens with its step in progress at its middle, fits within the timeline and scrolls past it', async () => {
    // Sixty steps, a why on every third, that of the one in progress among them.
    const steps = Array.from({ length: 60 }, (_, index) =>
      step(code(index), index < 30 ? 'done' : index === 30 ? 'now' : 'pending', {
        why: index % 3 === 0 ? `Round ${index}: the review before it found more` : null,
      }),
    );
    const screen = await mount(<Progress steps={steps} />);
    const { button, pop, body, rows, row, whys } = partsOf(screen);
    await button.click();
    await expect.element(rows).toHaveLength(60);
    await expect.element(whys).toHaveLength(20);
    expect(Math.abs(underMiddle(body, row(30)))).toBeLessThanOrEqual(1);
    expect(scrolled(body).furthest).toBeGreaterThan(600);
    const [feed, own] = [boxOf(screen.getByTestId('feed')), boxOf(pop)];
    expect(own.top).toBeGreaterThanOrEqual(feed.top);
    expect(own.bottom).toBeLessThanOrEqual(feed.bottom);
  });

  test('opens with its first step in progress, or with none its first not started, at its middle; a step near the list’s end stays at that end', async () => {
    // Sixty steps: those before `done` done, those of `going` in progress.
    const steps = (done: number, going: number[]) =>
      Array.from({ length: 60 }, (_, index) => step(code(index), going.includes(index) ? 'now' : index < done ? 'done' : 'pending'));
    const screen = await mount(<Progress steps={steps(40, [30, 50])} />);
    const { button, pop, body, rows, row } = partsOf(screen);
    const opened = async (done: number, going: number[]) => {
      await screen.rerender(<Progress steps={steps(done, going)} />);
      await button.click();
      await expect.element(rows).toHaveLength(60);
      return scrolled(body);
    };
    const shut = async () => {
      await button.click();
      await expect.element(pop).not.toBeInTheDocument();
    };

    expect((await opened(40, [30, 50])).furthest).toBeGreaterThan(600);
    expect(Math.abs(underMiddle(body, row(30)))).toBeLessThanOrEqual(1);
    await shut();
    await opened(25, []);
    expect(Math.abs(underMiddle(body, row(25)))).toBeLessThanOrEqual(1);
    await shut();
    const { top, furthest } = await opened(58, [58]);
    expect(Math.abs(top - furthest)).toBeLessThanOrEqual(1);
  });

  test('at the timeline’s end, opens above its button, within the timeline', async () => {
    const steps = Array.from({ length: 10 }, (_, index) => step(`s${index}`, index === 0 ? 'now' : 'pending'));
    const screen = await mount(<Progress steps={steps} above={<div style={{ flex: 'none', height: 1200 }} />} />);
    const { button, pop, body, rows } = partsOf(screen);
    const feed = screen.getByTestId('feed');
    feed.element().scrollTo({ top: 10_000, behavior: 'instant' });
    await button.click();
    await expect.element(rows).toHaveLength(10);
    expect(boxOf(pop).bottom).toBeLessThanOrEqual(boxOf(button).top);
    expect(boxOf(pop).top).toBeGreaterThanOrEqual(boxOf(feed).top);
    expect(scrolled(body).furthest).toBe(0);
  });
});

describe('On a phone', () => {
  test('the button keeps its label beside the donut, inside its item, and its popover stays within the window', async () => {
    await page.viewport(PHONE.width, PHONE.height);
    const screen = await mount(<Progress steps={[step('a', 'done'), step('review-2', 'now')]} />);
    const { button, pop } = partsOf(screen);
    await expect.element(button.css('.plan-ring')).toBeVisible();
    await expect.element(button.css('.step-name')).toBeVisible();
    await expect.element(button.css('.step-name')).toHaveTextContent('Step review-2');
    const [item, own] = [boxOf(screen.getByTestId('item')), boxOf(button)];
    expect(own.left).toBeGreaterThanOrEqual(item.left);
    expect(own.right).toBeLessThanOrEqual(item.right);

    await button.click();
    await expect.element(pop).toBeVisible();
    expect(boxOf(pop).left).toBeGreaterThanOrEqual(0);
    expect(boxOf(pop).right).toBeLessThanOrEqual(PHONE.width);
  });

  test('a step’s why stands under its label, a long one, a long path in it too, wrapping within the popover, the button keeping the label alone', async () => {
    await page.viewport(PHONE.width, PHONE.height);
    // Up to 120 characters, a path in full among them, which has no place to break but within a word.
    const why = 'The review found the downgrade left the column behind in backend/alembic/versions/0042_add_halt_file_column_to_usage.py';
    expect(why).toHaveLength(119);
    const screen = await mount(<Progress steps={[step('a', 'done'), step('review-2', 'now', { why })]} />);
    const { button, pop, body, row, whys } = partsOf(screen);
    await expect.element(button.css('.step-name')).toHaveTextContent('Step review-2');
    expect(screen.getByTestId('item').element().textContent).not.toContain(why);

    await button.click();
    await expect.element(whys).toHaveLength(1);
    expect(textsOf(whys)).toEqual([why]);
    const look = whyLook(row(1));
    expect(look.under).toBeLessThanOrEqual(0.5);
    expect(look.under).toBeGreaterThanOrEqual(-2);
    expect(Math.abs(look.left)).toBeLessThanOrEqual(0.5);
    expect(look.lines).toBeGreaterThan(1);
    expect(look.size).toBeLessThan(look.labelSize);
    const own = boxOf(pop);
    expect(own.left).toBeGreaterThanOrEqual(0);
    expect(own.right).toBeLessThanOrEqual(PHONE.width);
    expect(own.top).toBeGreaterThanOrEqual(0);
    expect(own.bottom).toBeLessThanOrEqual(PHONE.height);
    expect(boxOf(whys).right).toBeLessThanOrEqual(own.right);
    expect(body.element().scrollWidth).toBeLessThanOrEqual(body.element().clientWidth);
  });
});
