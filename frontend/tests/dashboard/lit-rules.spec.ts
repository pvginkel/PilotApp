/**
 * Which of a color's values are lit (F164.4), held with no page, the module being pure: a press while
 * every value is lit lights that one alone; on a muted one it lights that as well; on a lit one it mutes
 * it, on the last one lit it lights them all again; the values folded into one, and the value of none,
 * light as any other. A state that lights none of the values the answer has, or each of them, lights them
 * all. Over a label the chart shows what lighting its value would do, over one lit what is lit. And what a
 * chart's marks say of the value they are of: a bar's parts in the rows, a series' columns and dots, none
 * where no color splits them. No browser, no backend.
 */

import { expect, test } from '@playwright/test';
import { litDoes, litOf, pressed, shownOver, type Lit } from '@/lib/dashboard/lit';
import { legendOf } from '@/lib/dashboard/legend';
import { layOut as layOutRows, type Rows } from '@/lib/dashboard/rows-layout';
import { readState, writeState } from '@/lib/dashboard/state';
import { colored, item, layOut, panel, point, ratio, series, week } from '../support/dashboard-series';

const VALUES = ['chat', 'work', null, '…'];

const held = (lit: Lit) => (lit === null ? null : [...lit]);

test('A press while every value is lit lights that one alone, and one on it again lights them all', () => {
  const alone = pressed(null, 'work', VALUES);
  expect(held(alone)).toEqual(['work']);
  expect(pressed(alone, 'work', VALUES)).toBeNull();
});

test('A press on a muted value lights it as well, on a lit one mutes it; the value of none and the values folded into one light as any other', () => {
  const two = pressed(pressed(null, null, VALUES), '…', VALUES);
  expect(held(two)).toEqual([null, '…']);
  expect(held(pressed(two, null, VALUES))).toEqual(['…']);
  // The last muted one lit is every one.
  const three = pressed(two, 'chat', VALUES);
  expect(held(three)).toEqual([null, '…', 'chat']);
  expect(pressed(three, 'work', VALUES)).toBeNull();
});

test('A legend of one value has none to mute', () => {
  expect(pressed(null, 'work', ['work'])).toBeNull();
});

test('A state that lights none of the answer’s values, or each of them, lights them all; one it has no longer is passed over', () => {
  expect(litOf(null, VALUES)).toBeNull();
  expect(litOf(['gone'], VALUES)).toBeNull();
  expect(litOf(VALUES, VALUES)).toBeNull();
  expect(held(litOf(['gone', null], VALUES))).toEqual([null]);
});

test('Over a label is shown what lighting its value would do, and over a lit one what is lit', () => {
  const lit = pressed(null, 'work', VALUES);
  expect(held(shownOver(null, 'chat', VALUES))).toEqual(['chat']);
  expect(held(shownOver(lit, 'chat', VALUES))).toEqual(['work', 'chat']);
  expect(shownOver(lit, 'work', VALUES)).toBe(lit);
});

test('A label’s tooltip says what a press on it does', () => {
  const lit = pressed(null, 'work', VALUES);
  expect([litDoes(null, 'work'), litDoes(lit, 'chat'), litDoes(lit, 'work'), litDoes(pressed(lit, 'chat', VALUES), 'work')]).toEqual([
    'Light this one alone, the rest muted',
    'Light this one as well',
    'Light them all again',
    'Mute this one',
  ]);
});

test('The legend names each value as a state’s lit= does: none by ~, the values folded into one by …', () => {
  const color = colored(0, 0, 3);
  color.values[1] = { ...color.values[1], key: null, label: '(Outside Pilot)' };
  const values = legendOf(series('qweek', [panel('cost.sum', { stacks: true })], [week(12, [1])], { color }), ['Cost'])!.values.map(({ value }) => value);
  expect(values).toEqual(['s0', null, '…']);
  const state = { ...readState('t=qw&by=project&m=cost.sum&col=source'), lit: values.slice(1) };
  expect(writeState(state)).toBe('t=qw&by=project&m=cost.sum&col=source&lit=%E2%80%A6,~');
  expect(readState(writeState(state)).lit).toEqual(['…', null]);
});

test.describe('A mark says which value it is of', () => {
  test('in the rows each part of a bar the color splits, and none of a bar it does not', () => {
    const measures = [panel('cost.sum', { stacks: true }), panel('turns.count')];
    const rows = [{ ...point('p1', [5, 2], { split: [[0, 3, 2], null] }), label: 'Recipes' }];
    const answer = {
      by: { key: 'project', label: 'Project', group: 'part' },
      measures,
      color: colored(0, 0, 3),
      all: { values: [5, 2], n: [1, 1], split: null, marks: null },
      rows,
      sort: { direction: 'desc', column: 'cost.sum' },
      total_rows: 1,
      zone: 'Europe/Amsterdam',
    } as unknown as Rows;
    const { cells } = layOutRows(answer, { width: 1000, relative: false, all: false, measure: (text) => text.length * 5, names: ['Cost', 'Pilot turns'], ringOf: () => null }).rows[0];
    expect(cells.map(({ segments }) => segments.map(({ value, fill }) => [value, fill]))).toEqual([
      [
        [1, 'var(--series-1)'],
        [2, 'var(--series-other)'],
      ],
      [[null, 'var(--series-other)']],
    ]);
  });

  test('in a series each column’s part and each point’s dot; a column no color splits, a point with none and an item’s dot, none', () => {
    const answer = series(
      'qweek',
      [panel('cost.sum', { stacks: true }), ratio('r:overhead'), panel('cost.median.pturn', { kind: 'items', dots: [item(0, 2)], total_dots: 1 })],
      [week(5, [3, 0.2, 2], { split: [[1, 2], null, null], color: 1 }), week(12, [4, 0.5, null], { color: null })],
      { color: colored(0, 0) },
    );
    const { panels } = layOut(answer);
    expect(panels.map(({ columns, dots }) => [...columns, ...dots].map(({ value }) => value))).toEqual([[0, 1, null], [1, null], [null]]);
  });
});
