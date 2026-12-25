/**
 * The rules of the events under a series (F164.2, F164.6), held with no page, the modules being pure.
 * Which kinds are drawn: the errors alone until chosen, a choice kept only where it departs from that.
 * A kind's sign: one of its own for each of Pilot's, the dot for any other. The strip under the axis:
 * a cell on each point that holds an event of a kind drawn, an error's apart; its room kept while the
 * events are on their way, given up where they failed; why an answer holds none. Its points matched by
 * key, so that a window holds its own, in Options' counts too. The pointer's panel: a point's events by
 * kind, the errors first, before the item under the pointer. And what the events are read of. No
 * browser, no backend.
 */

import { expect, test } from '@playwright/test';
import { eventDrawn, eventTurned, signOf } from '@/lib/dashboard/events';
import { eventLines, eventsOf } from '@/lib/dashboard/series-events';
import { seriesCross, seriesTip } from '@/lib/dashboard/series-pointer';
import { inWindow } from '@/lib/dashboard/series-window';
import { eventsKey, readState } from '@/lib/dashboard/state';
import { day, item, layOut, ordered, panel, series, strip, WORDS } from '../support/dashboard-series';

const COST = [panel('cost.sum')];

/** Five days, 100 px each from 74 px on, 1 $ each. */
const days = series('day', COST, [9, 10, 11, 12, 13].map((of) => day(of, [1])));

/** An error on the 9th, both sorts on the 10th, none that is an error on the 12th, and one on a day the series lacks. */
const held = strip([
  ['2026-11-09', [1, 0, 0, 0]],
  ['2026-11-10', [0, 2, 3, 0]],
  ['2026-11-12', [0, 0, 0, 1]],
  ['2026-11-20', [5, 0, 0, 0]],
]);

/** The cells of a path, each as its left and its width. */
const cells = (d: string | null) => Array.from((d ?? '').matchAll(/M([\d.]+),[\d.]+h([\d.]+)/g), ([, x, width]) => [Number(x), Number(width)]);

test.describe('A kind of event', () => {
  test('is drawn as the chart has it until it is chosen, and a choice is kept where it departs from that alone', () => {
    expect([eventDrawn(null, 'burnt', true), eventDrawn(null, 'stirred', false)]).toEqual([true, false]);
    const off = eventTurned(null, 'burnt', true);
    expect(off).toEqual([{ kind: 'burnt', drawn: false }]);
    expect(eventDrawn(off, 'burnt', true)).toBe(false);
    const both = eventTurned(off, 'stirred', false);
    expect(both).toEqual([{ kind: 'burnt', drawn: false }, { kind: 'stirred', drawn: true }]);
    expect(eventTurned(both, 'burnt', true)).toEqual([{ kind: 'stirred', drawn: true }]);
    expect(eventTurned(off, 'burnt', true)).toBeNull();
    // A link may write out what the chart draws by itself.
    expect(eventTurned([{ kind: 'burnt', drawn: true }], 'burnt', true)).toEqual([{ kind: 'burnt', drawn: false }]);
  });

  test('has a sign of its own where it is one of Pilot’s, and the dot where it is any other', () => {
    const own = ['api_retry', 'api_error', 'hook_error', 'model_fallback', 'max_tokens', 'refusal', 'output_saved', 'interrupt', 'denied', 'compaction', 'rewind', 'cache_miss', 'past_ttl'];
    const dot = signOf('burnt');
    expect(dot).toMatchObject({ shape: 'disc', dot: true });
    expect(new Set([dot, ...own.map(signOf)].map((sign) => JSON.stringify(sign))).size).toBe(own.length + 1);
    // No name a kind may have is one of the language's own.
    expect([signOf('constructor'), signOf('toString')]).toEqual([dot, dot]);
  });
});

test.describe('The strip', () => {
  test('has a cell on each point with an event of a kind drawn, one that holds an error apart, the errors’ alone until others are chosen', () => {
    const { strip: marks, bottom, foot, height } = layOut(days, { events: held });
    expect(cells(marks!.errors)).toEqual([[75, 98], [175, 98]]);
    expect(marks!.others).toBeNull();
    expect(marks!.none).toBeNull();
    // Between the axis and its names, which it moves down.
    expect(foot).toBe(bottom + 14);
    expect([marks!.top > bottom, marks!.top + marks!.height < foot]).toEqual([true, true]);
    expect(height).toBe(layOut(days).height + 14);

    const chosen = layOut(days, { events: held, eventKinds: [{ kind: 'tasted', drawn: true }, { kind: 'stirred', drawn: true }, { kind: 'burnt', drawn: false }] }).strip!;
    expect(cells(chosen.errors)).toEqual([[175, 98]]);
    expect(cells(chosen.others)).toEqual([[375, 98]]);
    // The day that holds both sorts is no error's once its error is off.
    const none = layOut(days, { events: held, eventKinds: [{ kind: 'spilt', drawn: false }, { kind: 'stirred', drawn: true }] }).strip!;
    expect([cells(none.errors), cells(none.others)]).toEqual([[[75, 98]], [[175, 98]]]);
  });

  test('keeps an error 2 px wide and any other 1 px where the points stand closer than that', () => {
    const at = (index: number) => new Date(Date.UTC(2026, 10, 1) + index * 60_000).toISOString();
    const many = series('session_start', COST, Array.from({ length: 1000 }, (_, index) => ordered(at(index), [1])));
    const events = strip([[at(10), [1, 0, 0, 0]], [at(500), [0, 0, 1, 0]]]);
    const marks = layOut(many, { width: 592, events, eventKinds: [{ kind: 'stirred', drawn: true }] }).strip!;
    expect([cells(marks.errors), cells(marks.others)]).toEqual([[[78.25, 2]], [[323.75, 1]]]);
  });

  test('keeps its room while the events are on their way, and has none where they failed, or where the axis is no line', () => {
    const [waiting, answered, failed, none] = (['waiting', held, 'failed', null] as const).map((events) => layOut(days, { events }));
    expect([waiting.strip, failed.strip, none.strip]).toEqual([null, null, null]);
    expect([waiting.height, waiting.foot, waiting.names]).toEqual([answered.height, answered.foot, answered.names]);
    expect([failed.height, failed.foot]).toEqual([none.height, none.bottom]);
    // Nothing over the axis moves.
    for (const layout of [answered, failed, none]) expect([layout.bottom, layout.panels]).toEqual([waiting.bottom, waiting.panels]);
  });

  test('says why it holds none: the server’s reason, or that the scope has none; the kinds of one that holds some may be off', () => {
    const none = (more: Parameters<typeof strip>[1]) => layOut(days, { width: 592, events: strip([], more) }).strip!.none;
    expect(none({ kinds: [] })).toBe('No events in this scope');
    expect(none({ kinds: [], refused: 'The strip counts events, which have no oven' })).toBe('The strip counts events, which have no oven');
    // Cut to the plot, 228 px of a card's 320.
    expect(layOut(days, { width: 320, events: strip([], { kinds: [], refused: 'The strip counts events, which have no oven of their own' }) }).strip!.none).toMatch(/^The strip counts events, .*…$/);
    const off = layOut(days, { events: held, eventKinds: [{ kind: 'burnt', drawn: false }, { kind: 'spilt', drawn: false }] }).strip!;
    expect(off).toMatchObject({ none: null, others: null, errors: null });
  });

  test('takes in the pointer: the crosshair goes down through it', () => {
    const layout = layOut(days, { events: held });
    expect(seriesCross(layout, { point: 1, dot: null })).toEqual([{ x: 224, top: layout.top, bottom: layout.foot, on: true, label: null }]);
  });
});

test.describe('In a window', () => {
  const seconds = (at: string) => Date.parse(at) / 1000;
  // The 12th and the 13th.
  const view = inWindow(days, [seconds('2026-11-11T23:00:00Z'), seconds('2026-11-13T23:00:00Z')]);

  test('the cells are its points’, and Options counts theirs, every kind of the scope’s standing', () => {
    const marks = layOut(view, { width: 492, events: held, eventKinds: [{ kind: 'tasted', drawn: true }] }).strip!;
    expect([cells(marks.errors), cells(marks.others)]).toEqual([[], [[75, 198]]]);
    const counts = (points: typeof days) => eventsOf(held, points, null).map(({ label, isError, count, drawn }) => [label, isError, count, drawn]);
    // The day the series lacks is in no count.
    expect(counts(days)).toEqual([['It burnt', true, 1, true], ['It spilt', true, 2, true], ['It stirred', false, 3, false], ['It tasted', false, 1, false]]);
    expect(counts(view)).toEqual([['It burnt', true, 0, true], ['It spilt', true, 0, true], ['It stirred', false, 0, false], ['It tasted', false, 1, false]]);
  });
});

test.describe('The pointer’s panel', () => {
  const chosen = [{ kind: 'burnt', drawn: false }];

  test('counts the events of its point by kind, the errors first, telling one not drawn apart; it has no line of a point with none, nor before they have come', () => {
    expect(eventLines(held, days.points[1], chosen)).toEqual([
      { kind: 'head', words: '5 events', inner: true },
      { kind: 'event', name: 'It spilt', words: '2', isError: true, drawn: true },
      { kind: 'event', name: 'It stirred', words: '3', isError: false, drawn: false },
    ]);
    expect(eventLines(held, days.points[0], chosen)).toEqual([
      { kind: 'head', words: '1 event', inner: true },
      { kind: 'event', name: 'It burnt', words: '1', isError: true, drawn: false },
    ]);
    expect(eventLines(held, days.points[2], null)).toEqual([]);
    for (const events of ['waiting', 'failed', null] as const) expect(eventLines(events, days.points[1], null)).toEqual([]);
  });

  test('has them after the measures and before the item under the pointer', () => {
    const turns = series('day', [panel('cost.median.pturn', { kind: 'items', aggregate: 'median', grain: 'pturn', dots: [item(0, 2, { label: 'Turn 1' })] })], [day(9, [2])]);
    const lines = seriesTip(turns, { point: 0, dot: { panel: 0, at: 0, x: 0, y: 0, fill: '' } }, ['Cost'], WORDS, eventLines(held, turns.points[0], null), false);
    expect(lines.map((line) => (line.kind === 'figure' || line.kind === 'event' ? line.name : line.words))).toEqual(['Mon 9 Nov', 'Cost', '1 event', 'It burnt', 'Turn 1 — 12 Nov 11:00', 'cost.median.pturn']);
  });
});

test('The events are read of the points and the scope, and of no figure, color, focus, band or look', () => {
  const scope = 't=all&by=project&p=time,day&dr=psession:4&c=source:interactive&b=misses';
  const more = '&m=cost.sum&m=calls.count&col=model&d=items&sel=p1&f=psession:4&rel=1&mk=none&dw=cols:off&roll=5,5&ev=-api_error&z=1,2';
  expect(eventsKey(readState(`${scope}${more}`))).toBe(scope);
  expect(eventsKey(readState(scope))).toBe(scope);
});
