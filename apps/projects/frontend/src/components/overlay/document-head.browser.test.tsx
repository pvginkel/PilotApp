/**
 * A document's head in three lines (F28.2), in its tab and on a phone in its view alike. The first
 * is the title, two lines at most, ellipsized, its whole words its tooltip, with the head's buttons
 * level with its first line, on a phone on the arrow back's middle. The second is the plan step, in
 * the sans and muted, two lines at most, ellipsized. The third is the segment bar, then the status,
 * *Unsent* and *Edited <time>* (F28.7), whole, under the bar where the line has no room for it, a bar
 * alone still too wide shrinking its segments. The second and the third run under the buttons, from
 * the title's left edge to the head's right, and a line with nothing on it is left out; the head
 * says no project, no dot and no role. The project's own documents have the title alone, led by
 * their icon. Off a phone Pilot's job stands on the first line however long its words; on a phone its
 * row stands under the three lines, over Pilot's alert, the head's last line (F28.10, F168.6). Among
 * the buttons, the copy puts the document's text as written on the clipboard (D7, F187.4). An
 * attachment's head is attachment-sheet.browser.test.tsx's.
 */

import { NotebookText } from 'lucide-react';
import { describe, expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { ReadOnlyOverlay } from '@/components/overlay/read-only-overlay';
import type { BodyPart, TimelineItem } from '@/hooks/use-timeline';
import { ALERT, alertIn } from '@/testing/alert';
import { boxOf } from 'pilot-ui/testing/boxes';
import { copies } from 'pilot-ui/testing/clipboard';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { coloursOf, computedColour } from 'pilot-ui/testing/colours';
import { documentIn, section, VAN } from '@/testing/document';
import { mount, newToasts } from '@/testing/mount';
import { ADA, PROJECT_ID } from '@/testing/on-timeline';
import { documentOf, Opened, sheetOf } from '@/testing/sheet';
import { block, option, prose, work } from '@/testing/timeline';

/** A phone's zoom until a size is picked, 107 % (pilot-ui's size.ts): a length of the page's in the window's pixels. */
const PHONE_ZOOM = 32 / 30;

const LONG_TITLE =
  'The survey of the northern shore, with every campsite walked, each pitch measured, the water tested at both ends of the lake, the ferry times checked against the summer table and the farmer’s word on fires written down for whoever comes next year';
// 25 words, the most a plan's save takes, longer than two lines of any head.
const LONG_STEP = `Walk the northern shore ${Array.from({ length: 21 }, (_, index) => `wordwordword${index}`).join(' ')}`;
const stepOf = (title: string): TimelineItem['step'] => ({ id: 'walk', title });
const SHORT_STEP = stepOf('Walk the shore');
const AT = '2026-10-20T09:20:00Z';

/** So many asks, each under its heading, the first answered or none. */
const asks = (count: number, answered = false): BodyPart[] => [
  prose('We leave on Friday.'),
  ...Array.from({ length: count }, (_, index) =>
    section(
      `Ask ${index + 1}`,
      block({
        id: `D${index + 1}`,
        options: [option('Yes', { recommended: true }), option('No')],
        ...(answered && index === 0 && { answer: 'Yes', by: ADA, at: AT }),
      }),
    ),
  ).flat(),
];

const middle = ({ top, height }: DOMRect) => top + height / 2;

/** How many lines an element shows, and whether its text is cut. */
function linesOf(locator: Locator) {
  const shown = locator.element();
  return { lines: Math.round(shown.clientHeight / parseFloat(getComputedStyle(shown).lineHeight)), cut: shown.scrollHeight > shown.clientHeight };
}

const styleOf = (locator: Locator) => getComputedStyle(locator.element());

type Screen = Awaited<ReturnType<typeof mount>>;

function headIn(screen: Screen) {
  const root = screen.getByTestId('overlay.head');
  const part = (name: string) => root.getByTestId(`overlay.${name}`);
  const { bar, segments, unsent, edited } = documentIn(root);
  return {
    root,
    title: part('title'),
    step: part('step'),
    /** Its third line: the segment bar, then the status. */
    state: part('state'),
    bar,
    segments,
    status: part('status'),
    unsent,
    edited,
    copy: part('copy'),
    link: part('link'),
    discuss: part('discuss'),
    back: part('back'),
    job: part('job'),
    pulse: part('job.pulse'),
    alert: alertIn(root).root,
  };
}

/** The tab `width` wide, as the project list and the side panel beside it leave it. */
const narrowTo = (screen: Screen, width: number) => {
  (screen.css('.stage').element() as HTMLElement).style.width = `${width}px`;
};
/** What they leave of a window 1280 px wide, and of one 760 px wide. */
const [TAB, NARROW_TAB] = [600, 460];

describe.each([
  // The window's own zoom, and how many whole segments a line holds that has no room for the status after them.
  { where: 'A document’s head in its tab', phone: false, zoom: 1, filling: 17 },
  { where: 'A document’s head on a phone, in its view', phone: true, zoom: PHONE_ZOOM, filling: 10 },
])('$where', ({ phone, zoom, filling }) => {
  /** The document opened, its head by its parts, and drawn again as another document's. */
  async function opened(over: Partial<TimelineItem>) {
    if (phone) await page.viewport(390, 844);
    const data = (of: Partial<TimelineItem>) => documentOf({ title: 'The trip', body: asks(2), ...of }, 'We leave on Friday.\n');
    const { screen, redraw } = await sheetOf({ data: data(over), view: phone });
    if (!phone) narrowTo(screen, TAB);
    return { head: headIn(screen), draw: (next: Partial<TimelineItem>) => redraw({ data: data(next) }) };
  }

  /** The head's buttons, and a phone's arrow back, stand on the middle of the title's first line, right of it. */
  function expectLevelWithTitle({ title, back }: Pick<ReturnType<typeof headIn>, 'title' | 'back'>, buttons: Locator[]) {
    const at = boxOf(title);
    const first = at.top + (parseFloat(styleOf(title).lineHeight) * zoom) / 2;
    for (const button of buttons.map(boxOf)) {
      expect(Math.abs(middle(button) - first)).toBeLessThanOrEqual(1);
      expect(button.left).toBeGreaterThanOrEqual(at.right);
    }
    if (phone) expect(Math.abs(middle(boxOf(back)) - first)).toBeLessThanOrEqual(1);
  }

  /** The line starts at the title's left edge and ends at the last button's right one. */
  function expectAcross({ title, discuss }: ReturnType<typeof headIn>, line: Locator) {
    const [at, first, last] = [line, title, discuss].map(boxOf);
    expect(Math.abs(at.left - first.left)).toBeLessThanOrEqual(1);
    expect(at.right).toBeGreaterThanOrEqual(last.right - 1);
    expect(at.top).toBeGreaterThanOrEqual(first.bottom - 1);
    expect(at.top).toBeGreaterThanOrEqual(last.bottom - 6);
  }

  test('the title takes two lines at most, ellipsized, its whole words its tooltip, the buttons level with its first line; a short one takes one', async () => {
    const { head, draw } = await opened({ title: LONG_TITLE, step: SHORT_STEP });
    const buttons = [head.copy, head.link, head.discuss];
    await expect.element(head.title).toHaveTextContent(LONG_TITLE);
    await expect.element(head.title).toHaveAttribute('title', LONG_TITLE);
    expect(linesOf(head.title)).toEqual({ lines: 2, cut: true });
    expect(styleOf(head.title).webkitLineClamp).toBe('2');
    expectLevelWithTitle(head, buttons);

    await draw({ step: SHORT_STEP });
    await expect.element(head.title).toHaveTextContent('The trip');
    expect(linesOf(head.title)).toEqual({ lines: 1, cut: false });
    expectLevelWithTitle(head, buttons);
    // The three lines and no more: no project and no dot.
    await expect.element(head.root).toHaveTextContent('The tripWalk the shore');
  });

  test('the plan step stands under the title and the buttons, across the head, in the sans and muted, two lines at most, ellipsized; with no step the bar stands there, and with nothing to say the title is alone', async () => {
    const { head, draw } = await opened({ step: stepOf(LONG_STEP) });
    await expect.element(head.step).toHaveTextContent(LONG_STEP);
    await expect.element(head.step).toHaveAttribute('title', LONG_STEP);
    expect(linesOf(head.step)).toEqual({ lines: 2, cut: true });
    const [step, title, copy] = [head.step, head.title, head.copy].map(styleOf);
    expect(step.webkitLineClamp).toBe('2');
    expect(step.fontFamily).toBe(title.fontFamily);
    expect(step.fontFamily).not.toContain('monospace');
    expect(parseFloat(step.fontSize)).toBeLessThan(parseFloat(title.fontSize));
    // Muted as the head's icons are, which the title is not.
    expect(step.color).toBe(copy.color);
    expect(step.color).not.toBe(title.color);
    expectAcross(head, head.step);
    expect(boxOf(head.state).top).toBeGreaterThanOrEqual(boxOf(head.step).bottom);

    await draw({ step: SHORT_STEP });
    await expect.element(head.step).toHaveTextContent('Walk the shore');
    expect(linesOf(head.step)).toEqual({ lines: 1, cut: false });

    await draw({});
    await expect.element(head.segments).toHaveLength(2);
    expect(head.step.query()).toBeNull();
    expectAcross(head, head.state);
    expect(boxOf(head.state).top - boxOf(head.title).bottom).toBeLessThanOrEqual(8 * zoom);

    await draw({ body: asks(0) });
    await expect.element(head.root).toHaveTextContent('The trip');
    for (const none of [head.step, head.state]) expect(none.query()).toBeNull();
  });

  test('the status follows the segment bar, whole, and wraps under it where the line has no room for it; a bar alone still too wide shrinks its segments to fit', async () => {
    const { head, draw } = await opened({ step: SHORT_STEP });
    const answered = async (count: number) => {
      await draw({ step: SHORT_STEP, body: asks(count, true) });
      await expect.element(head.segments).toHaveLength(count);
      await expect.element(head.unsent).toHaveTextContent('Unsent');
      expectAcross(head, head.state);
      const [bar, segment, last, status, line] = [head.bar, head.segments.first(), head.segments.last(), head.status, head.state].map(boxOf);
      expect(Math.abs(bar.left - line.left)).toBeLessThanOrEqual(1);
      expect(last.right).toBeLessThanOrEqual(line.right + 1);
      return { bar, segment, status, line };
    };

    const few = await answered(3);
    expect(few.segment.width).toBeCloseTo(26 * zoom, 0);
    expect(Math.abs(middle(few.status) - middle(few.bar))).toBeLessThanOrEqual(1);
    expect(few.status.left - few.bar.right).toBeCloseTo(10 * zoom, 0);

    const full = await answered(filling);
    expect(full.segment.width).toBeCloseTo(26 * zoom, 0);
    expect(full.status.top).toBeGreaterThanOrEqual(full.bar.bottom);
    expect(Math.abs(full.status.left - full.bar.left)).toBeLessThanOrEqual(1);
    expect(full.status.width).toBeCloseTo(few.status.width, 0);

    const many = await answered(45);
    expect(many.segment.width).toBeLessThan(20 * zoom);
    expect(many.bar.right).toBeCloseTo(many.line.right, 0);
    expect(many.status.top).toBeGreaterThanOrEqual(many.bar.bottom);
    expect(many.status.width).toBeCloseTo(few.status.width, 0);
  });

  test.each([
    { where: 'beside a bar that leaves it room', count: 3, wrapped: false },
    { where: 'under one that leaves it none', count: filling, wrapped: true },
  ])('Edited <time> stands beside Unsent, with it $where', async ({ count, wrapped }) => {
    const { head } = await opened({ step: SHORT_STEP, body: asks(count, true), edited_at: AT });
    await expect.element(head.edited).toHaveTextContent('Edited 11:20');
    await expect.element(head.status).toHaveTextContent('UnsentEdited 11:20');
    const [bar, unsent, stamp, line] = [head.bar, head.unsent, head.edited, head.state].map(boxOf);
    expect(stamp.left).toBeGreaterThan(unsent.right);
    expect(stamp.right).toBeLessThanOrEqual(line.right + 1);
    expect(Math.abs(middle(stamp) - middle(unsent))).toBeLessThanOrEqual(3);
    if (wrapped) {
      expect(Math.min(unsent.top, stamp.top)).toBeGreaterThanOrEqual(bar.bottom);
      expect(Math.abs(unsent.left - bar.left)).toBeLessThanOrEqual(1);
    } else {
      expect(unsent.left).toBeGreaterThan(bar.right);
      expect(Math.abs(middle(unsent) - middle(bar))).toBeLessThanOrEqual(2);
    }
  });

  test('one of the project’s own documents’ is the title alone, led by its icon, two lines at most, the buttons level with its first', async () => {
    if (phone) await page.viewport(390, 844);
    const data = { link: 'https://pilot.example.com/projects/camping/handbook', title: LONG_TITLE, body: [prose('We leave no trace.')], writing: false };
    const screen = await mount(
      <Opened view={phone}>
        <ReadOnlyOverlay
          projectId={PROJECT_ID}
          read={{ data, error: null }}
          showing="handbook"
          path="handbook.md"
          role="Handbook"
          icon={NotebookText}
          materialLink={() => null}
        />
      </Opened>,
    );
    const head = headIn(screen);
    await expect.element(head.root).toHaveTextContent(LONG_TITLE);
    await expect.element(head.title).toHaveAttribute('title', LONG_TITLE);
    await expect.element(head.title.css('svg')).toHaveClass('lucide-notebook-text');
    expect(boxOf(head.title.css('svg')).left).toBeCloseTo(boxOf(head.title).left, 0);
    expect(linesOf(head.title)).toEqual({ lines: 2, cut: true });
    expectLevelWithTitle(head, [head.link, head.discuss]);
  });
});

describe('Pilot’s job and its alert in a document’s head', () => {
  const OFFERED = 'Starting the work offered on A1';
  /** A document of the person's with a job of Pilot's on it, running, and Pilot's alert. */
  const workedOn = (title: string) =>
    documentOf(
      {
        title,
        step: SHORT_STEP,
        body: [...asks(2, true), ...section('Book the van', VAN)],
        job: { id: '00000000-0000-4000-8000-0000000000b1', title: OFFERED, work: work({ pilots_own: true }) },
        send_alert: ALERT,
      },
      'We leave on Friday.\n',
    );

  test('in its tab the job stands on the first line with the buttons, its words cut short once the title is down to its least width, the line never wrapping, the alert under the segment bar', async () => {
    const { screen } = await sheetOf({ data: workedOn(LONG_TITLE) });
    const at = headIn(screen);
    const words = at.job.css('.job-title');

    for (const { width, cut } of [
      { width: TAB, cut: false },
      { width: NARROW_TAB, cut: true },
    ]) {
      narrowTo(screen, width);
      expect(words.element().scrollWidth > words.element().clientWidth).toBe(cut);
      await expect.element(at.job).toHaveTextContent(OFFERED);
      await expect.element(at.pulse).toBeVisible();
      const [title, job, copy, discuss, step, state, alert, head] = [at.title, at.job, at.copy, at.discuss, at.step, at.state, at.alert, at.root].map(boxOf);
      for (const each of [job, discuss]) expect(Math.abs(middle(each) - middle(copy))).toBeLessThanOrEqual(1);
      expect(Math.abs(middle(copy) - (title.top + title.height / 4))).toBeLessThanOrEqual(1);
      expect(title.width).toBeGreaterThan(80);
      expect(job.left).toBeGreaterThanOrEqual(title.right);
      expect(copy.left).toBeGreaterThanOrEqual(job.right);
      expect(discuss.right).toBeLessThanOrEqual(head.right);
      expect(step.top).toBeGreaterThanOrEqual(title.bottom);
      expect(alert.top).toBeGreaterThan(state.bottom);
    }
  });

  test('on a phone the running job’s button takes a row under the head’s three lines, its dot level with the title, over the alert, the head’s last line', async () => {
    await page.viewport(390, 844);
    const at = headIn((await sheetOf({ data: workedOn('The trip'), view: true })).screen);
    await expect.element(at.job).toHaveTextContent(OFFERED);

    const [title, step, state, job, dot, alert, head, copy] = [at.title, at.step, at.state, at.job, at.pulse, at.alert, at.root, at.copy].map(boxOf);
    expect(step.top).toBeGreaterThanOrEqual(title.bottom);
    expect(state.top).toBeGreaterThanOrEqual(step.bottom);
    expect(job.top).toBeGreaterThanOrEqual(state.bottom);
    expect(alert.top).toBeGreaterThanOrEqual(job.bottom);
    expect(head.bottom - alert.bottom).toBeLessThanOrEqual(12 * PHONE_ZOOM);
    expect(Math.abs(dot.left - title.left)).toBeLessThanOrEqual(1);
    expect(Math.abs(middle(copy) - middle(title))).toBeLessThanOrEqual(1);
  });
});

test('its copy, before the link icon and Discuss, copies its text as written, the check in the success green for a moment and a toast saying so', async () => {
  // Read from the item's own text, and not from its parts as drawn.
  const text = '---\nsummary: Where we go.\n---\n\nWe leave on **Friday**.\n\n## Which tent?\n\n```decision id=D1\noptions:\n  - Dome: up in five minutes\n  - Tunnel\nrecommend: Dome\n```\n\nWe pack on Thursday.\n';
  const [copied, toasts] = [copies(), newToasts()];
  const at = headIn((await sheetOf({ data: documentOf({ body: asks(1) }, text) }, { toasts })).screen);
  stopClock();
  await expect.element(at.copy).toHaveAttribute('title', 'Copy the document’s text');
  const [copy, link, discuss] = [at.copy, at.link, at.discuss].map(boxOf);
  expect(copy.right).toBeCloseTo(link.left, 0);
  expect(link.right).toBeCloseTo(discuss.left, 0);
  expect(copy.top).toBeCloseTo(discuss.top, 0);

  await at.copy.click();
  await expect.element(at.copy).toHaveAttribute('data-copy-state', 'success');
  expect(coloursOf(at.copy.css('.lucide-check').element()).text).toEqual(computedColour('hsl(var(--success))'));
  expect(await copied.text()).toBe(text);
  expect(toasts.showSuccess.mock.calls).toEqual([['Document’s text copied', 'copy']]);
  await advance(1_500);
  await expect.element(at.copy).toHaveAttribute('data-copy-state', 'idle');
});
