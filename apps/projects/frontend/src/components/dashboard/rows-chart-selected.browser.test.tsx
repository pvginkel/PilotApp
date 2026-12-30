/**
 * The row of the call selected in the reader (F165.6) among the rows by Call: marked, brought into sight in
 * the main area where the call was pressed in the drawer, held where it stands where it was pressed itself,
 * and so are the rows whose items the drawer lists, whatever wraps over them as it opens and as its divider
 * is dragged (use-selected-row.ts). The view holds its state and its selection as the screen does, in a
 * window too low for its rows, the drawer beside it a button a call, which selects it as pressed where the
 * test says.
 */

import { useState } from 'react';
import { describe, expect, test } from 'vitest';
import { commands, page, type Locator } from 'vitest/browser';
import { QuickFiltersBody } from '@/components/dashboard/quick-filters';
import { useCallSelection, type SelectedFrom } from '@/hooks/use-call-selection';
import { useMeasureHeads } from '@/hooks/use-measure-heads';
import { itemsOf } from '@/lib/dashboard/items';
import { readingFrom } from '@/lib/dashboard/reader';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { readState, type ViewState } from '@/lib/dashboard/state';
import { boxOf } from 'pilot-ui/testing/boxes';
import { ViewOn } from '@/testing/dash';
import { answered, answerOf, figure, MEASURES, row } from '@/testing/dashboard';
import { WORDS } from '@/testing/dashboard-series';
import { dragLine, useDrawerSlots } from '@/testing/drawer';
import { mount } from '@/testing/mount';
import { pickSize } from '@/testing/size';

const words = { ...WORDS, measures: { ...MEASURES, figures: [...MEASURES.figures!, figure('ctx', 'Peak context', 'call', 'max')] } };

const VIEW = 't=all&by=call&m=cost.sum&m=ctx.max&col=call_class';
const READING = `${VIEW}&d=items&it=conversation,c1`;

const CLASSES = ['A brief of Pilot’s', 'After a tool’s result', 'After a person’s message'];

/** As many Calls of a conversation, the earlier the dearer and the smaller its context, each of a class. */
const callsOf = (count: number) =>
  answerOf(
    [answered('cost.sum', 'Cost'), answered('ctx.max', 'Peak context', { format: 'tokens', aggregate: 'max', stacks: false })],
    Array.from({ length: count }, (_, index) => {
      const cost = (count - index) / 100;
      const split = [CLASSES.map((_label, of) => (of === index % CLASSES.length ? cost : 0)), null];
      return row(`${index + 1}`, `Call ${index + 1}`, [cost, 1_000 * (index + 1)], { at: '2026-11-12T08:31:00Z', conversation: 'c1', split });
    }),
    {
      address: `#dash/${VIEW}`,
      by: { key: 'call', label: 'Call', group: 'part' },
      color: { key: 'call_class', label: 'Call class', values: CLASSES.map((label, index) => ({ key: `class-${index}`, label, total: 0.45, others: 0 })) },
    },
  );

const CALLS = callsOf(16);
/** The same sorted by their context, the other way round. */
const BY_CONTEXT: Rows = { ...CALLS, rows: [...CALLS.rows].reverse(), sort: { column: 'ctx.max', direction: 'desc' } };

const QUICK = ['Cache misses', 'Compactions', 'Tool use denied', 'Outlier rows'].map((label, index) => ({
  id: `q${index}`,
  key: `q${index}`,
  label,
  condition: 'miss:1',
  marks: false,
  amount: 'cost',
  note: null,
  offered: true,
  saved_at: '2026-11-20T09:00:00Z',
}));
const COUNTS = QUICK.map(({ key }) => ({ key, count: 12_345, amount: 123.45 }));

interface CallsViewProps {
  /** The state it opens on. */
  from: string;
  answer?: Rows;
  /** Where a call pressed in the drawer is pressed. */
  presses?: SelectedFrom;
  /** The quick filters' counts have come. */
  counted?: boolean;
}

function CallsView({ from, answer: unsorted = CALLS, presses = 'rail', counted = true }: CallsViewProps) {
  const [state, setState] = useState(() => readState(from));
  const [selection, selected] = useCallSelection(state);
  const place = (next: ViewState, pressed?: SelectedFrom) => {
    setState(next);
    if (pressed !== undefined && next.call !== null) selected({ call: next.call, from: pressed });
  };
  const answer = state.sort?.column === 'ctx.max' ? BY_CONTEXT : unsorted;
  const heads = useMeasureHeads(state, answer, (next) => place(next), words)!;
  const drawer = state.drawer && (
    <div className="dash-drawer-body" style={{ overflow: 'auto' }}>
      <button type="button" onClick={() => place({ ...state, drawer: false })}>
        Close
      </button>
      <button type="button" onClick={() => place({ ...state, time: readState('t=c,2020-01-01,').time })}>
        Another time
      </button>
      {unsorted.rows.map(({ key }) => (
        <button key={key} type="button" aria-pressed={selection?.call === Number(key)} onClick={() => place({ ...state, call: Number(key) }, presses)}>
          Call {key}
        </button>
      ))}
    </div>
  );
  return (
    <>
      {/* A row selected elsewhere on the page, which is none of the chart's. */}
      <svg width={0} height={0} style={{ position: 'absolute' }} aria-hidden="true">
        <g className="row sel">
          <rect className="bg" />
        </g>
      </svg>
      <ViewOn
        cardHead
        state={state}
        answer={answer}
        words={words}
        heads={heads}
        selection={selection}
        scope={
          <section className="dash-scope">
            <QuickFiltersBody state={state} label={(_, value) => value ?? ''} words={words} onState={place} offered={QUICK} counts={counted ? COUNTS : undefined} changing={false} pending={false} onRemove={() => undefined} />
          </section>
        }
        drills={{
          rows: (index) => {
            const { key, conversation } = answer.rows[index];
            return conversation === null ? null : () => place(readingFrom(state, String(key), conversation, Number(key)), 'chart');
          },
          series: undefined,
        }}
        onItems={(pressed) => place(itemsOf(state, pressed && { value: String(pressed.key) }))}
        {...useDrawerSlots(drawer || null)}
      />
    </>
  );
}

/** The next two frames, in which a box of another size is seen and followed. */
const frames = () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));

/** The view opened at `width` by `height` on a desktop's screen, by its parts. */
async function opened(view: CallsViewProps, width = 2000, height = 420) {
  await page.viewport(width, height);
  await commands.desktopScreen();
  const screen = await mount(<CallsView {...view} />);
  const [main, chart, drawer] = [screen.getByTestId('dashboard.main'), screen.getByTestId('dashboard.rows'), screen.getByTestId('dashboard.drawer')];
  await expect.element(chart).toBeVisible();
  const rowOf = (call: number) => chart.css(`[data-key="${call}"]`);
  const topOf = (of: Locator) => of.element().firstElementChild!.getBoundingClientRect().top;
  return {
    main,
    drawer,
    all: screen.getByTestId('dashboard.all'),
    divider: screen.getByTestId('dashboard.drawer.divider'),
    sortBy: (name: string) => screen.getByTestId('dashboard.heads').getByRole('button', { name, exact: true }),
    draw: (next: CallsViewProps) => screen.rerender(<CallsView {...next} />),
    rowOf,
    press: (of: Locator) => of.getByTestId('dashboard.row.value').first().click(),
    pressInDrawer: (name: string) => drawer.getByRole('button', { name, exact: true }).click(),
    keys: () => chart.css('.row').elements().map((each) => each.getAttribute('data-key')),
    /** The calls whose rows are marked. */
    marked: () => chart.css('.row.sel[aria-current="true"]').elements().map((each) => Number(each.getAttribute('data-key'))),
    scrollTo: (top: number) => {
      main.element().scrollTop = top;
    },
    scrollTop: () => main.element().scrollTop,
    /** Whether a row stands whole in sight, under the headings. */
    inSight: (call: number) => {
      const { top, bottom } = boxOf(rowOf(call).css('.bg'));
      return top >= boxOf(screen.getByTestId('dashboard.heads')).bottom && bottom <= boxOf(main).bottom;
    },
    topOf,
    /** The height of what stands over the rows. */
    over: () => boxOf(chart).top + main.element().scrollTop,
    /** Polls that `of` stands where it `stood`, to the pixel, a line's height being half of one. */
    stands: (of: Locator, stood: number) => expect.poll(() => Math.abs(topOf(of) - stood)).toBeLessThanOrEqual(1),
  };
}

describe('A call selected', () => {
  test.each([
    ['on the rail', 'rail'],
    ['by its bar', 'bar'],
    ['from the drawer’s list', 'drawer'],
  ] as const)('%s has its row marked and brought into sight, again at a press on the call selected already; with none selected no row is marked', async (_where, presses) => {
    const view = await opened({ from: READING, presses });
    expect(view.marked()).toEqual([]);
    expect(view.inSight(14)).toBe(false);

    await view.pressInDrawer('Call 14');
    await expect.poll(view.marked).toEqual([14]);
    expect(view.inSight(14)).toBe(true);

    view.scrollTo(0);
    expect(view.inSight(14)).toBe(false);
    await view.pressInDrawer('Call 14');
    await expect.poll(() => view.inSight(14)).toBe(true);

    await view.pressInDrawer('Close');
    await expect.element(view.drawer).not.toBeInTheDocument();
    expect(view.marked()).toEqual([]);
  });

  test('from the drawer’s list has its row brought into sight at 110 % too', async () => {
    pickSize(4);
    // So far down that a figure in the window's pixels would miss it.
    const view = await opened({ from: READING, presses: 'drawer', answer: callsOf(40) }, 2000, 300);
    expect(view.inSight(30)).toBe(false);
    await view.pressInDrawer('Call 30');
    await expect.poll(view.marked).toEqual([30]);
    expect(view.inSight(30)).toBe(true);
  });

  test('by its row is marked, the main area left where it is, also as it is pressed again', async () => {
    const view = await opened({ from: READING });
    view.rowOf(9).element().scrollIntoView({ block: 'end' });
    const stood = view.scrollTop();
    expect(stood).toBeGreaterThan(0);
    await view.press(view.rowOf(9));
    await expect.poll(view.marked).toEqual([9]);
    expect(view.scrollTop()).toBe(stood);
    await view.press(view.rowOf(9));
    await frames();
    expect(view.marked()).toEqual([9]);
    expect(view.scrollTop()).toBe(stood);
  });

  test('has its row marked in its new place as the rows are sorted, the main area left where it is', async () => {
    const view = await opened({ from: READING });
    await view.pressInDrawer('Call 3');
    await expect.poll(view.marked).toEqual([3]);
    view.scrollTo(0);
    expect(view.keys().indexOf('3')).toBe(2);

    await view.sortBy('Peak context').click();
    await expect.poll(() => view.keys().indexOf('3')).toBe(13);
    expect(view.marked()).toEqual([3]);
    expect(view.inSight(3)).toBe(false);
    expect(view.scrollTop()).toBe(0);
  });

  test('from its address has its row marked and the rows at their top, also as the quick filters take another line over them', async () => {
    const from = `${READING}&call=14`;
    const view = await opened({ from, counted: false }, 1600);
    expect(view.marked()).toEqual([14]);
    const over = view.over();

    await view.draw({ from });
    await expect.poll(view.over).toBeGreaterThan(over);
    await frames();
    expect(view.scrollTop()).toBe(0);
    expect(view.inSight(14)).toBe(false);
  });
});

test('Rows that are no Calls have none marked and stand where they are, whatever is selected in the reader', async () => {
  const turns = { ...CALLS, address: CALLS.address.replace('by=call', 'by=pturn'), by: { key: 'pturn', label: 'Pilot turn', group: 'part' as const }, rows: CALLS.rows.map((each) => ({ ...each, conversation: null })) };
  const view = await opened({ from: READING.replace('by=call', 'by=pturn'), answer: turns });
  view.scrollTo(40);
  await view.pressInDrawer('Call 14');
  await expect.element(view.drawer.getByRole('button', { name: 'Call 14' })).toHaveAttribute('aria-pressed', 'true');
  expect(view.marked()).toEqual([]);
  expect(view.scrollTop()).toBe(40);
});

describe('The rows stand where they were pressed as the drawer opens beside them, though more wraps over them', () => {
  test('from a row pressed, and as the divider is dragged, one far down the list too', async () => {
    const view = await opened({ from: VIEW }, 1600, 600);
    for (const [call, scroll] of [
      [6, 0],
      [12, 150],
    ]) {
      view.scrollTo(scroll);
      const row = view.rowOf(call);
      const [stood, over] = [view.topOf(row), view.over()];
      await view.press(row);
      await expect.poll(view.marked).toEqual([call]);
      await expect.poll(view.over).toBeGreaterThan(over);
      await view.stands(row, stood);

      // The main area at its least: more wraps yet.
      const wraps = view.over();
      await dragLine(view.divider, -500);
      await expect.poll(view.over).toBeGreaterThan(wraps);
      await view.stands(row, stood);
      const least = view.over();
      await dragLine(view.divider, 360);
      await expect.poll(view.over).toBeLessThan(least);
      await view.stands(row, stood);
      await view.pressInDrawer('Close');
      await expect.element(view.drawer).not.toBeInTheDocument();
    }
  });

  test('from a row’s items’ sign and from the All row', async () => {
    const view = await opened({ from: VIEW }, 1600, 600);
    const row = view.rowOf(6);
    for (const [pressed, press] of [
      [row, () => row.getByTestId('dashboard.row.items').click()],
      [view.all, () => view.all.click()],
    ] as const) {
      await pressed.hover();
      const [stood, over] = [view.topOf(pressed), view.over()];
      await press();
      await expect.element(view.drawer).toBeVisible();
      await expect.poll(view.over).toBeGreaterThan(over);
      await view.stands(pressed, stood);
      if (pressed === row) await view.pressInDrawer('Close');
    }
  });

  test('but not in another place, whose rows stay at their top as the quick filters take another line over them', async () => {
    const view = await opened({ from: VIEW }, 1600, 600);
    await view.all.click();
    await view.pressInDrawer('Another time');
    await view.draw({ from: VIEW, counted: false });
    await frames();
    view.scrollTo(0);
    const over = view.over();

    await view.draw({ from: VIEW });
    await expect.poll(view.over).toBeGreaterThan(over);
    await frames();
    expect(view.scrollTop()).toBe(0);
  });
});
