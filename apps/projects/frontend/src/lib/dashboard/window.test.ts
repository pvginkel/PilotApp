/**
 * The rules of a chart's window on any line (F164.5): a window moved, made wider and narrower about a
 * place; the place a window lies in, which any change of lets it go; and the windows Undo goes back
 * over.
 */

import { expect, test } from 'vitest';
import { readState } from '@/lib/dashboard/state';
import { onLine, panned, scaled, stepped, stepsAt, undone, wheelScale, windowed } from '@/lib/dashboard/window';

test('A stretch moves along its line and grows or narrows about a place that stands still, inside the whole and no shorter than the least, about its middle', () => {
  const line = { whole: [0, 20], least: 2 } as const;
  expect(panned([4, 9], 3)).toEqual([7, 12]);
  expect(onLine(line, panned([4, 9], -6))).toEqual([0, 5]);
  expect(onLine(line, panned([4, 9], 40))).toEqual([15, 20]);
  expect(scaled([4, 8], 0.5)).toEqual([5, 7]);
  // Three quarters along before and after.
  expect(scaled([4, 8], 2, 7)).toEqual([1, 9]);
  expect(onLine(line, [5.2, 5.6]).map((side) => Number(side.toFixed(6)))).toEqual([4.4, 6.4]);
  expect(onLine(line, [-10, 40])).toEqual([0, 20]);

  // A notch towards the person widens, one away undoes it; however far, no more than e times.
  expect(wheelScale(100)).toBeCloseTo(1.49, 2);
  expect(wheelScale(100) * wheelScale(-100)).toBeCloseTo(1, 10);
  expect([wheelScale(9_000), wheelScale(-9_000)]).toEqual([Math.E, 1 / Math.E]);
});

const VIEW = 't=l8&by=project&p=time,day&m=cost.sum&dr=project:p1@project&c=source:work&b=misses&col=source&f=pturn:7&z=1,2';

test('A window is let go with the place it lies in, by any change of the time, the By, the presentation, the grain, the drill, the chips, the quick filters or the focus, and by no other', () => {
  const was = readState(VIEW);
  const kept = (from: string, to: string) => windowed(was, readState(VIEW.replace(from, to))).zoom;
  const moves: [string, string][] = [
    ['t=l8', 't=qw'],
    ['by=project', 'by=model'],
    ['p=time,day', 'p=order'],
    ['p=time,day', 'p=time,qweek'],
    ['dr=project:p1@project', 'dr=project:p2@project'],
    ['c=source:work', 'c=~source:work'],
    ['b=misses', 'b=outliers'],
    ['&f=pturn:7', ''],
  ];
  for (const [from, to] of moves) expect(kept(from, to), `${from} to ${to}`).toBeNull();
  const others: [string, string][] = [
    ['m=cost.sum', 'm=cost.sum&m=calls.count'],
    ['col=source', 'col=none&o=asc,cost.sum&sel=~&roll=5,5&d=items&rel=1&dw=cols:off'],
  ];
  for (const [from, to] of others) expect(kept(from, to), `${from} to ${to}`).toEqual([1, 2]);
});

test('Undo goes back over the zooms alone, to the exact window before each, for as long as the window is the one they led to', () => {
  const at = (zoom: readonly [number, number] | null, place = VIEW) => ({ ...readState(place), zoom });
  const one = stepped(undefined, at(null), [10, 90], true);
  const two = stepped(one, at([10, 90]), [20, 40], true);
  const moved = stepped(two, at([20, 40]), [30, 50], false);
  expect(stepsAt(moved, at([30, 50]))).toEqual([null, [10, 90]]);

  const back = undone(stepsAt(moved, at([30, 50])), at([30, 50]));
  expect(back.zoom).toEqual([10, 90]);
  expect(stepsAt(back, at([10, 90]))).toEqual([null]);
  expect(undone(stepsAt(back, at([10, 90])), at([10, 90]))).toMatchObject({ zoom: null, before: [] });

  // Another window, a link's or an entry gone back to, or another place has none; a zoom there begins anew.
  expect(stepsAt(moved, at([1, 2]))).toEqual([]);
  expect(stepsAt(moved, at([30, 50], VIEW.replace('t=l8', 't=qw')))).toEqual([]);
  expect(stepped(moved, at([1, 2]), [5, 6], true).before).toEqual([[1, 2]]);
  expect(stepsAt(undefined, at(null))).toEqual([]);
});
