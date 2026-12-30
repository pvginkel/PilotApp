/**
 * The badge of the time a running work item still takes (F156.7, F156.8), from the estimate as the
 * server gives it, after a project's name in its head and in a work item's head: at rest a clock and
 * the time left; longer than usual the alert, red with the clock's alert, an em dash where the time
 * stood once the step has outrun every past one of its kind, the time left on a step the workflow
 * marked, or the icon alone where there is no estimate. Its figures (F156.13), on hover and on a press,
 * closed by Esc, a press elsewhere and the badge: a red badge's sentence first (F156.14), naming the work
 * item in the head and "It" on the work item, else in the head the work item's title; then *So far*,
 * *Normal* and *Slow* for the running step, several a row each by its label, and for the run, and
 * each step's longest under them, naming no kind; kept inside the pane that clips them, and on a phone
 * spanning the page. The numbers, and what moves the badge, are the backend's and tests/work/estimate.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { EtaBadge } from '@/components/shared/eta-badge';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { computedColour, coloursOf } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';
import { pickSize } from '@/testing/size';
import { estimate, stepFigures } from '@/testing/timeline';
import { tap } from 'pilot-ui/testing/touch';

type Estimate = ReturnType<typeof estimate>;

const TITLE = 'Running slice 049';
const PHONE = { width: 390, height: 844 };

interface BothProps {
  of: Estimate;
  phone?: boolean;
  /** The timeline's width, and what stands before the badge in the work item's head's row. */
  width?: number | string;
  before?: number;
}

/** The badge in both its places: after the project's name in its head, and in the head of the work item on the timeline. */
const Both = ({ of, phone = false, width = '100%', before = 80 }: BothProps) => (
  <div className="flex h-window flex-col">
    <ShellKeys />
    <header className={phone ? 'feed-head phone-head' : 'feed-head'}>
      <h1 data-testid="name">Camping</h1>
      <EtaBadge estimate={of} title={TITLE} testId="head" />
      <div className="grow" />
    </header>
    <div className="scroll-frame feed-frame">
      <div className="feed scroll-view" style={{ width }} data-testid="feed">
        <div className="feed-inner">
          <article className="item open">
            <div className="item-head">
              <span style={{ width: before }} />
              <div className="work-eta">
                <EtaBadge estimate={of} testId="item" />
              </div>
            </div>
            <div className="item-body">
              <div className="item-title" data-testid="title">
                {TITLE}
              </div>
            </div>
          </article>
        </div>
      </div>
    </div>
  </div>
);

type Screen = Awaited<ReturnType<typeof mount>>;

const badgeIn = (screen: Screen, testId: 'head' | 'item') => ({
  badge: screen.getByTestId(testId),
  pop: screen.getByTestId(`${testId}.pop`),
  says: screen.getByTestId(`${testId}.says`),
  title: screen.getByTestId(`${testId}.title`),
  table: screen.getByTestId(`${testId}.figures`),
  steps: screen.getByTestId(`${testId}.figures.step`),
  run: screen.getByTestId(`${testId}.figures.run`),
  red: screen.getByTestId(`${testId}.figures.red`),
});

/** The badge drawn in both its places. */
async function drawn(props: BothProps) {
  const screen = await mount(<Both {...props} />);
  return { screen, head: badgeIn(screen, 'head'), item: badgeIn(screen, 'item'), redraw: (next: BothProps) => screen.rerender(<Both {...next} />) };
}

/** A row of the figures as its cells read: its name, *So far*, *Normal* and *Slow*. */
const cells = (row: Locator) => textsOf(row.css('th, td'));
const redLine = (minutes: string, timings: number) => `Red past ${minutes}: none of the last ${timings} such steps ran longer.`;
/** What the pop holds, in order, by the class of each part: the sentence, the title, the table, the lines under it. */
const partsOf = (pop: Locator) => Array.from(pop.element().children, (part) => part.className);

/** Hover, a press, the keyboard's too, and what closes it: the badge's figures as they open in either place. */
async function opensAndCloses({ screen, head, item }: Awaited<ReturnType<typeof drawn>>) {
  await expect.element(item.pop).not.toBeVisible();
  await item.badge.hover();
  await expect.element(item.pop).toBeVisible();
  await head.badge.hover();
  await expect.element(item.pop).not.toBeVisible();
  await expect.element(head.pop).toBeVisible();
  await userEvent.unhover(head.badge);
  await expect.element(head.pop).not.toBeVisible();

  // On a press, which the keyboard makes too; Esc closes it.
  (item.badge.element() as HTMLElement).focus();
  await userEvent.keyboard('{Enter}');
  await expect.element(item.badge).toHaveAttribute('aria-expanded', 'true');
  await expect.element(item.pop).toBeVisible();
  await userEvent.keyboard('{Escape}');
  await expect.element(item.badge).toHaveAttribute('aria-expanded', 'false');
  await expect.element(item.pop).not.toBeVisible();

  // A press on the badge opens and closes it, and a press elsewhere closes it.
  await head.badge.click();
  await expect.element(head.badge).toHaveAttribute('aria-expanded', 'true');
  await head.badge.click();
  await expect.element(head.badge).toHaveAttribute('aria-expanded', 'false');
  await head.badge.click();
  await expect.element(head.badge).toHaveAttribute('aria-expanded', 'true');
  await screen.getByTestId('title').click();
  await expect.element(head.badge).toHaveAttribute('aria-expanded', 'false');
  await expect.element(head.pop).not.toBeVisible();
}

describe('At rest', () => {
  test('its figures are, in the head after the work item’s title, So far, Normal and Slow of the running step and the run, in minutes under an hour and hours and minutes from one, and the step’s longest, naming no kind', async () => {
    const { head, item } = await drawn({ of: estimate() });
    for (const { badge, pop, says, table, steps, run, red } of [head, item]) {
      await expect.element(badge).toHaveTextContent('20 min');
      await expect.element(badge).toHaveRole('button');
      await expect.element(badge).toHaveAccessibleName('20 min left');
      await expect.element(badge).toHaveAttribute('aria-expanded', 'false');
      await expect.element(badge).not.toHaveClass('long');
      await expect.element(says).not.toBeInTheDocument();
      expect(cells(table.css('thead tr'))).toEqual(['', 'So far', 'Normal', 'Slow']);
      await expect.element(steps).toHaveLength(1);
      expect(cells(steps)).toEqual(['This step', '2 min', '10 min', '10 min']);
      expect(cells(run)).toEqual(['The run', '52 min', '1 h 10 min', '1 h 50 min']);
      expect(textsOf(red)).toEqual([redLine('10 min', 10)]);
      expect(pop.element().textContent).not.toContain('code-writer');
    }
    // On the work item the table first; in the head the work item's title.
    await expect.element(item.title).not.toBeInTheDocument();
    expect(partsOf(item.pop)).toEqual(['eta-figures', 'eta-red']);
    await expect.element(head.title).toHaveTextContent(TITLE);
    expect(partsOf(head.pop)).toEqual(['eta-title', 'eta-figures', 'eta-red']);

    // Under its badge from the badge's left; the title within the table's width.
    await head.badge.hover();
    await expect.element(head.pop).toBeVisible();
    const [badge, pop, title, table] = [head.badge, head.pop, head.title, head.table].map(boxOf);
    expect(pop!.top).toBeGreaterThanOrEqual(badge!.bottom);
    expect(pop!.left).toBeCloseTo(badge!.left, 0);
    expect(title!.width).toBeLessThanOrEqual(table!.width + 0.5);
  });

  test('its figures open on hover and on a press, the keyboard’s too, and close on Esc and on a press elsewhere, in both places', async () => {
    await opensAndCloses(await drawn({ of: estimate() }));
  });

  test('two steps running have a row each by its label and a line each, in the list’s order, in both places', async () => {
    const of = estimate({
      minutes: 15,
      run_figures: { so_far_minutes: 104, normal_minutes: 75, slow_minutes: 120 },
      step_figures: [
        stepFigures({ timings: 15 }),
        stepFigures({ kind: 'code-reviewer', label: 'Step other', normal_minutes: 5, slow_minutes: 5, longest_minutes: 5, timings: 5 }),
      ],
    });
    const { head, item } = await drawn({ of });
    for (const { steps, run, red } of [head, item]) {
      await expect.element(steps).toHaveLength(2);
      expect(cells(steps.nth(0))).toEqual(['Step running', '2 min', '10 min', '10 min']);
      expect(cells(steps.nth(1))).toEqual(['Step other', '2 min', '5 min', '5 min']);
      expect(cells(run)).toEqual(['The run', '1 h 44 min', '1 h 15 min', '2 h']);
      expect(textsOf(red)).toEqual([redLine('10 min', 15), redLine('5 min', 5)]);
    }
  });

  test('far right in a narrow timeline its figures move left, whole inside the timeline', async () => {
    const { screen, item } = await drawn({ of: estimate(), width: 460, before: 250 });
    await item.badge.hover();
    await expect.element(item.pop).toBeVisible();
    const [feed, badge, pop, table] = [screen.getByTestId('feed'), item.badge, item.pop, item.table].map(boxOf);
    expect(pop!.left).toBeLessThan(badge!.left);
    expect(pop!.right).toBeCloseTo(feed!.right - 8, 0);
    expect(table!.left).toBeGreaterThan(pop!.left);
    expect(table!.right).toBeLessThan(pop!.right);
  });
});

describe('Longer than usual', () => {
  const RAN = estimate().ran_seconds / 60;
  const outrun = (who: string) => `${who} has run ${RAN} min, longer than such work usually takes: it may be stuck.`;
  const marked = (who: string) => `${who} has run ${RAN} min, and its run marks this step as in trouble: it may be stuck.`;
  /** A step of a kind whose five timings took no time, run past them. */
  const QUICK = stepFigures({ kind: 'gate-sweep', so_far_minutes: 1, normal_minutes: 0, slow_minutes: 0, longest_minutes: 0, timings: 5 });

  test('once the running step has outrun every past one of its kind it is the alert: red, the clock’s alert and an em dash where the time stood; its figures open with its sentence first, naming the work item in the head', async () => {
    const both = await drawn({ of: estimate({ longer_than_usual: 'outrun', step_figures: [QUICK], run_figures: null }) });
    const { head, item } = both;
    for (const [{ badge, title, says, steps, run, red, pop }, sentence] of [
      [head, outrun(TITLE)],
      [item, outrun('It')],
    ] as const) {
      await expect.element(badge).toHaveTextContent('—');
      await expect.element(badge).toHaveClass('long');
      await expect.element(badge).toHaveRole('button');
      await expect.element(badge.css('svg')).toHaveClass('lucide-clock-alert');
      await expect.element(badge).toHaveAttribute('aria-expanded', 'false');
      expect(coloursOf(badge.element()).text).toEqual(computedColour('hsl(var(--destructive-text))'));
      await expect.element(says).toHaveTextContent(sentence);
      await expect.element(badge).toHaveAccessibleName(sentence);
      await expect.element(title).not.toBeInTheDocument();
      // The sentence, then the step's row past its longest, and the line under it.
      expect(partsOf(pop)).toEqual(['eta-says', 'eta-figures', 'eta-red']);
      expect(cells(steps)).toEqual(['This step', '1 min', '0 min', '0 min']);
      await expect.element(run).not.toBeInTheDocument();
      expect(textsOf(red)).toEqual([redLine('0 min', 5)]);
    }

    // Under its badge, from the badge's left; the sentence within the table's width, wrapping there.
    await head.badge.hover();
    await expect.element(head.pop).toBeVisible();
    const [badge, pop, says, table] = [head.badge, head.pop, head.says, head.table].map(boxOf);
    expect(pop!.top).toBeGreaterThanOrEqual(badge!.bottom);
    expect(pop!.left).toBeCloseTo(badge!.left, 0);
    expect(says!.width).toBeLessThanOrEqual(table!.width + 0.5);
    expect(says!.height).toBeGreaterThan(30);
    await userEvent.unhover(head.badge);

    await opensAndCloses(both);
  });

  test('on a step the workflow marked it is the alert with the time left, its sentence the mark’s, which it keeps once the step has also outrun every past one of its kind, the badge then an em dash', async () => {
    const { head, item, redraw } = await drawn({ of: estimate({ minutes: 10, longer_than_usual: 'marked', marked: true }) });
    for (const [{ badge, says, steps }, who] of [
      [head, TITLE],
      [item, 'It'],
    ] as const) {
      await expect.element(badge).toHaveTextContent('10 min');
      await expect.element(badge).toHaveClass('long');
      await expect.element(badge).toHaveRole('button');
      await expect.element(badge.css('svg')).toHaveClass('lucide-clock-alert');
      // Named by the time left it shows, then its sentence.
      await expect.element(badge).toHaveAccessibleName(`10 min left. ${marked(who)}`);
      await expect.element(says).toHaveTextContent(marked(who));
      expect(cells(steps)).toEqual(['This step', '2 min', '10 min', '10 min']);
    }

    // Marked and outrun, the mark taken back and set again: the em dash throughout, the sentence the mark's while it stands.
    for (const mark of [true, false, true]) {
      await redraw({ of: estimate({ minutes: 10, longer_than_usual: 'outrun', marked: mark, step_figures: [QUICK] }) });
      for (const [{ badge, says, steps }, who] of [
        [head, TITLE],
        [item, 'It'],
      ] as const) {
        const sentence = mark ? marked(who) : outrun(who);
        await expect.element(badge).toHaveAccessibleName(sentence);
        await expect.element(badge).toHaveTextContent('—');
        await expect.element(badge).toHaveClass('long');
        await expect.element(says).toHaveTextContent(sentence);
        expect(cells(steps)).toEqual(['This step', '1 min', '0 min', '0 min']);
      }
    }
  });

  test('where the work item has no estimate a marked step has the alert alone, its sentence alone in its figures’ place', async () => {
    const { head, item } = await drawn({ of: estimate({ kind: null, minutes: null, longer_than_usual: 'marked', marked: true, step_figures: [], run_figures: null }) });
    for (const { badge } of [head, item]) {
      expect(badge.element().textContent).toBe('');
      await expect.element(badge).toHaveClass('long');
      await expect.element(badge.css('svg')).toHaveClass('lucide-clock-alert');
    }
    await item.badge.click();
    await expect.element(item.pop).toBeVisible();
    await expect.element(item.says).toHaveTextContent(marked('It'));
    await expect.element(item.badge).toHaveAccessibleName(marked('It'));
    expect(partsOf(item.pop)).toEqual(['eta-says']);
    expect(boxOf(item.pop).width).toBeLessThanOrEqual(300);
  });
});

test('On a phone at a step picked, 110 %, its figures span the page under the badge, 8 px of the page’s in from each side, the head’s and a work item’s', async () => {
  await page.viewport(PHONE.width, PHONE.height);
  pickSize(4);
  const zoom = 33 / 30;
  const { screen, head, item } = await drawn({ of: estimate(), phone: true });
  const tapOn = (locator: Locator) => {
    const { left, top, width, height } = boxOf(locator);
    return tap({ x: left + width / 2, y: top + height / 2 });
  };
  for (const { badge, pop } of [head, item]) {
    await tapOn(badge);
    await expect.element(pop).toBeVisible();
    const whole = boxOf(pop);
    expect(Math.abs(whole.left - 8 * zoom)).toBeLessThanOrEqual(1);
    expect(Math.abs(whole.right - (PHONE.width - 8 * zoom))).toBeLessThanOrEqual(1);
    await tapOn(screen.getByTestId('name'));
    await expect.element(pop).not.toBeVisible();
  }
});
