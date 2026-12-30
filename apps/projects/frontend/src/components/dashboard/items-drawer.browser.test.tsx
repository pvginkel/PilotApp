/**
 * The items' drawer as it is drawn (items-drawer.tsx; F165.1), on the items a test gives: its place beside
 * the chart, what its head names, how many items it says there are and the grains it offers, each item's
 * name, time and columns, the calls of one opened, an event's among them; a heading's sort; the focus's
 * ring on an item; a press on each; and its scroll, both ways, its headings in sight. What a column holds,
 * in which order a list stands and what a press leads to are items.test.ts's; its width is
 * drawer-divider.browser.test.tsx's.
 */

import { describe, expect, test } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import type { Answer } from '@/lib/dashboard/queries';
import type { Items } from '@/lib/dashboard/items';
import { readState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { ViewOn } from '@/testing/dash';
import { answered, answerOf, dimension, row, withFocus } from '@/testing/dashboard';
import { day, panel, series, WORDS as SERIES_WORDS } from '@/testing/dashboard-series';
import { listOf, useDrawerSlots } from '@/testing/drawer';
import { CONVERSATION, item, list, MISS, MODEL } from '@/testing/items';
import { mount } from '@/testing/mount';

/** The catalogue's words with a unit of work, a model, an event's kind and the grain of the events. */
const WORDS = {
  ...SERIES_WORDS,
  dimensions: {
    ...SERIES_WORDS.dimensions!,
    dimensions: [...SERIES_WORDS.dimensions!.dimensions!, dimension('errand', 'part', { label: 'Errand' }), dimension('model', 'attribute', { label: 'Model' }), dimension('event_kind', 'attribute', { label: 'Event kind' })],
  },
  measures: { ...SERIES_WORDS.measures!, grains: [...SERIES_WORDS.measures!.grains!, { key: 'event', one: 'event', many: 'events', figures: [], shows: [] }] },
};

const NAMES: Record<string, string> = { r1: 'Recipes', b1: 'Bikes', 'pturn 36': 'Turn 1 · brief', compaction: 'Compaction' };
const label = (part: string, value: string | null) => (value === null ? `(No ${part === 'errand' ? 'Errand' : part})` : (NAMES[value] ?? NAMES[`${part} ${value}`]));

const SPICES = 'Sort the spices';
const JARS = 'Explore · Find where the jars are counted';
const CHAT = 'Project chat';
const RIDES = 'Tidy the ride notes';

const FIGURES: Items['figures'] = [
  { key: 'cost', label: 'Cost', format: 'usd', kinds: null },
  { key: 'calls', label: 'Calls', format: 'count', kinds: null },
];
const conversation = (key: string, name: string, first: string, values: number[]) => item(key, { label: name, first, values, kinds: [null, null], conversation: key });
/** The conversations of a project's, the earliest first, and one of another's after them. */
const RECIPES = [
  conversation('c1', SPICES, '2026-11-08T23:05:00Z', [0.85, 7]),
  conversation('c2', JARS, '2026-11-08T23:06:00Z', [0.01, 3]),
  conversation('c3', CHAT, '2026-11-09T09:00:00Z', [0.25, 3]),
];
const conversations = (...more: Items['items']) => list('conversation', [...RECIPES, ...more], { figures: FIGURES });
const ALL = conversations(conversation('c4', RIDES, '2026-11-10T09:00:00Z', [1.18, 3]));

const turns = list(
  'pturn',
  ['Turn 1 · brief', 'Turn 1 · person', 'Turn 2 · person', 'Turn 1 · brief', 'Turn 2 · continuation'].map((name, at) => item(36 + at, { label: name, values: [1, 40], kinds: [null, null] })),
  { grain: { key: 'pturn', one: 'Pilot turn', many: 'Pilot turns', figures: [], shows: [] } },
);

/** The calls of an item, the call `at` in the conversation `lies[at]`, one of them a miss's, each with its tokens by their kinds. */
const calls = (lies: readonly string[], shows = [CONVERSATION, MODEL, MISS]) =>
  list(
    'call',
    lies.map((name, at) =>
      item(at + 1, {
        label: `Call ${at + 1}`,
        first: new Date(Date.UTC(2026, 10, 8, 23, 5, at)).toISOString(),
        values: [0.1, 1300],
        kinds: [null, [1300, 0]],
        shown: [{ key: name, label: name }, { key: 'opus', label: 'claude-opus-4-5' }, at === 3 ? { key: 1, label: 'Cache miss' } : { key: 0, label: 'No miss' }].slice(3 - shows.length),
        conversation: name,
        call: at + 1,
      }),
    ),
    { shows },
  );

/** The Pilot sessions, the one of the key `focus` holding the focus. */
const sessions = (focus: string | null = null) =>
  list(
    'psession',
    [
      ['s2', '#2 Sort the spices'],
      ['s3', CHAT],
      ['s1', '#2 Tidy the ride notes'],
    ].map(([key, name]) => item(key, { label: name, values: [1, 40], kinds: [null, null], focus: key === focus })),
    { grain: { key: 'psession', one: 'Pilot session', many: 'Pilot sessions', figures: [], shows: [] } },
  );

describe('The items’ drawer', () => {
  /** A view on `answer`, its drawer open or closed. */
  function Beside({ answer, open }: { answer: Answer; open: boolean }) {
    const slots = useDrawerSlots(open ? <p>The items</p> : null);
    return <ViewOn state={readState(answer.address)} answer={answer} {...slots} />;
  }

  test('stands at the main area’s right, the rows narrowed beside it', async () => {
    const rows = answerOf([answered('cost.sum', 'Cost')], [row('r1', 'Recipes', [1.11])]);
    const screen = await mount(<Beside answer={rows} open={false} />);
    const chart = screen.getByTestId('dashboard.rows');
    await expect.element(chart).toBeVisible();
    const wide = boxOf(chart).width;

    await screen.rerender(<Beside answer={rows} open />);

    await expect.poll(() => boxOf(chart).width).toBeLessThan(wide / 2);
    const [main, drawer] = [boxOf(screen.getByTestId('dashboard.main')), boxOf(screen.getByTestId('dashboard.drawer'))];
    expect(drawer.left).toBeCloseTo(main.right, 0);
    expect(drawer.top).toBeCloseTo(main.top, 0);
    expect(boxOf(chart).right).toBeLessThanOrEqual(drawer.left);
  });

  test('stands beside a series', async () => {
    const days = series('day', [panel('cost.sum')], [day(1, [3]), day(2, [6])], { address: '#dash/t=all&by=project&p=time,day&m=cost.sum&col=none' });
    const screen = await mount(<Beside answer={days} open />);
    const plot = screen.getByTestId('dashboard.series');
    await expect.element(plot).toBeVisible();
    await expect.poll(() => boxOf(plot).right).toBeLessThanOrEqual(boxOf(screen.getByTestId('dashboard.drawer')).left);
  });

  test('says what its items are of: the By’s row, the row of none, or All, over time the grain, and the item opened, an event by its kind', async () => {
    const titled = await listOf({ items: ALL, words: WORDS, label });
    const said = async (state: string) => {
      await titled.draw({ state: `t=all&${state}&d=items` });
      return titled.title.element().textContent;
    };
    expect(await said('by=project&m=cost.sum&col=none')).toBe('Items of Project All');
    expect(await said('by=project&m=cost.sum&col=none&sel=r1')).toBe('Items of Project Recipes');
    expect(await said('by=errand&p=table&m=cost.sum&col=none&sel=~')).toBe('Items of Errand (No Errand)');
    expect(await said('by=model&m=cost.sum&col=none')).toBe('Items of Model All');
    expect(await said('by=project&p=time,day&m=cost.sum&col=none')).toBe('Items of Day All');
    expect(await said('by=project&m=cost.sum&col=none&sel=b1&ig=pturn&it=pturn,36')).toBe('Items of Project Bikes › Pilot turn Turn 1 · brief');
    expect(await said('by=project&m=cost.sum&col=none&ig=event&it=event,compaction:4')).toBe('Items of Project All › Event Compaction');
  });
});

describe('The list', () => {
  test('has each item’s name with its time under it and its figures, says how many there are and at which grain, and offers the catalogue’s', async () => {
    const drawer = await listOf({ items: conversations(), words: WORDS });
    expect(textsOf(drawer.names)).toEqual([SPICES, JARS, CHAT]);
    await expect.element(drawer.count).toHaveTextContent('3 conversations');
    await expect.element(drawer.grain).toHaveValue('conversation');
    await expect.element(drawer.times.first()).toMatchTextContent(/^\d{1,2} [A-Z][a-z]{2}( \d{4})? \d{2}:\d{2}$/);
    expect(drawer.column('Cost')).toEqual(['$0.85', '$0.01', '$0.25']);
    expect(drawer.column('Calls')).toEqual(['7', '3', '3']);
    expect(textsOf(drawer.grain.getByRole('option'))).toEqual(['Projects', 'Pilot sessions', 'Pilot turns', 'Conversations', 'Calls', 'Events']);

    await drawer.grain.selectOptions('Pilot turns');
    expect(drawer.moves.grain.mock.calls).toEqual([['pturn']]);
    await drawer.draw({ items: turns });
    await expect.element(drawer.count).toHaveTextContent('5 Pilot turns');
  });

  test('opens an item by a press on its row and by its name with the keyboard', async () => {
    const drawer = await listOf({ items: turns, words: WORDS });
    await drawer.items.first().click();
    (drawer.item('Turn 2 · continuation').getByRole('button').element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    expect(drawer.moves.open.mock.calls).toEqual([
      ['pturn', turns.items[0]],
      ['pturn', turns.items[4]],
    ]);
  });

  test('of an item’s calls has each one’s conversation where they lie in several, its time to the second, its tokens by their kinds and a cache miss of the one that had it, no grain, and the way back', async () => {
    const state = 't=all&by=project&m=cost.sum&col=none&d=items&ig=pturn&it=pturn,36';
    const drawer = await listOf({ items: calls([SPICES, SPICES, JARS, SPICES, JARS, SPICES, JARS, SPICES]), state, words: WORDS });
    await expect.element(drawer.count).toHaveTextContent('8 calls in 2 conversations');
    await expect.element(drawer.names.first()).toHaveTextContent('Call 1');
    await expect.element(drawer.times.first()).toMatchTextContent(/ \d{2}:\d{2}:\d{2}$/);
    expect(new Set(drawer.column('Conversation'))).toEqual(new Set([SPICES, JARS]));
    expect(drawer.column('Input')[0]).toBe('1.3k');
    expect(drawer.column('Cache miss')).toEqual(['', '', '', 'Cache miss', '', '', '', '']);
    expect(drawer.grain.query()).toBeNull();
    await drawer.back.click();
    expect(drawer.moves.back).toHaveBeenCalledTimes(1);

    await drawer.draw({ items: calls([SPICES, SPICES], [MODEL, MISS]) });
    await expect.element(drawer.count).toHaveTextContent('2 calls');
    expect(drawer.sort('Conversation').query()).toBeNull();
  });

  test('of events names each by its time, its kind in a column, and opens the call that holds one', async () => {
    const kinds = ['Compaction', 'Cache miss', 'Cache miss', 'Wait past the cache’s lifetime'];
    const events = list(
      'event',
      kinds.map((kind, at) =>
        item(`${at}:4`, {
          detail: { qualifier: null, tool: null, characters: null, denial: null, command: null, trigger: null, model: null },
          shown: [{ key: `${at}`, label: kind }],
        }),
      ),
      { figures: [], shows: [{ key: 'event_kind', label: 'Event kind', group: 'attribute' }] },
    );
    const drawer = await listOf({ items: events, state: 't=all&by=project&m=cost.sum&col=none&d=items&ig=event', words: WORDS });
    await expect.element(drawer.count).toHaveTextContent('4 events');
    expect(drawer.column('Event kind')).toEqual(kinds);
    await expect.element(drawer.names.first()).toMatchTextContent(/ \d{2}:\d{2}:\d{2}$/);
    await drawer.items.first().click();
    expect(drawer.moves.open.mock.calls).toEqual([['event', events.items[0]]]);

    await drawer.draw({ items: calls([SPICES], [MODEL, MISS]), state: 't=all&by=project&m=cost.sum&col=none&d=items&ig=event&it=event,compaction:4' });
    await expect.element(drawer.count).toHaveTextContent('1 call');
  });

  test('is sorted by a heading, largest first and then the other way, its arrow saying which; another list stands by that sort too, one of calls in its own', async () => {
    const drawer = await listOf({ items: ALL });
    const names = () => textsOf(drawer.names);
    expect(names()).toEqual([SPICES, JARS, CHAT, RIDES]);
    await expect.element(drawer.sort('First call')).toHaveTextContent('First call▲');

    await drawer.sort('Cost').click();
    expect(names()).toEqual([RIDES, SPICES, CHAT, JARS]);
    await expect.element(drawer.sort('Cost')).toHaveTextContent('Cost▼');
    await expect.element(drawer.sort('First call')).toHaveTextContent('First call');
    await drawer.sort('Cost').click();
    expect(names()).toEqual([JARS, CHAT, SPICES, RIDES]);
    await drawer.sort('Conversation').click();
    expect(names()).toEqual([RIDES, SPICES, CHAT, JARS]);

    await drawer.sort('Cost').click();
    await drawer.draw({ items: conversations() });
    expect(names()).toEqual([SPICES, CHAT, JARS]);
    await drawer.draw({ items: calls([SPICES, JARS]) });
    await expect.element(drawer.sort('Time')).toHaveTextContent('Time▲');
    await drawer.draw({ items: conversations() });
    expect(names()).toEqual([SPICES, CHAT, JARS]);
  });

  test('says how many items there are where it holds the first of them alone', async () => {
    const drawer = await listOf({ items: { ...ALL, items: ALL.items.slice(0, 2), total: 4 } });
    await expect.element(drawer.count).toHaveTextContent('The first 2 of 4 conversations, in time order');
    expect(textsOf(drawer.names)).toEqual([SPICES, JARS]);
  });

  test('with no items says so and counts none, and one that failed says it did not load', async () => {
    const drawer = await listOf({ items: list('conversation', []) });
    await expect.element(drawer.empty).toHaveTextContent('Nothing in this scope');
    await expect.element(drawer.count).toHaveTextContent('0 conversations');
    await drawer.draw({ items: undefined, failed: true });
    await expect.element(drawer.list).toHaveTextContent('The items did not load');
  });

  test('has the focus’s ring on an item a view can be opened on, under the pointer, which opens it; an item of a part with no things has none', async () => {
    const drawer = await listOf({ items: ALL, words: withFocus(WORDS) });
    await drawer.items.first().hover();
    expect(drawer.root.getByTestId('dashboard.focus-ring').query()).toBeNull();

    await drawer.draw({ items: sessions() });
    const ring = drawer.item(CHAT).getByTestId('dashboard.focus-ring');
    await expect.element(ring).not.toBeVisible();
    await drawer.item(CHAT).hover();
    await expect.element(ring).toBeVisible();
    await expect.element(ring).toHaveAccessibleName('Focus on this Pilot session: open the view on it');
    await ring.click();
    expect(drawer.focus.open.mock.calls).toEqual([['psession', 's3', CHAT]]);
    expect(drawer.moves.open).not.toHaveBeenCalled();
  });

  test('has the ring at rest on the focus’s item, and a press there drops the focus', async () => {
    const drawer = await listOf({ items: sessions('s3'), words: withFocus(WORDS) });
    const ring = (name: string) => drawer.item(name).getByTestId('dashboard.focus-ring');
    await expect.element(ring(CHAT)).toBeVisible();
    await expect.element(ring(CHAT)).toHaveAccessibleName('The focus. A click drops it; the drill path and the filters stay');
    await expect.element(ring('#2 Sort the spices')).not.toBeVisible();
    await ring(CHAT).click();
    expect(drawer.focus.drop).toHaveBeenCalledTimes(1);
    expect(drawer.focus.open).not.toHaveBeenCalled();
    expect(drawer.moves.open).not.toHaveBeenCalled();
  });

  test('scrolls both ways, its headings in sight and no cell wrapping', async () => {
    await page.viewport(1280, 420);
    await commands.desktopScreen();
    const drawer = await listOf({ items: calls(Array.from({ length: 16 }, (_, at) => [SPICES, JARS][at % 2])) });
    expect(drawer.items.elements()).toHaveLength(16);
    const heights = drawer.items.elements().map((each) => each.getBoundingClientRect().height);
    expect(Math.max(...heights) - Math.min(...heights)).toBeLessThan(2);

    const head = drawer.sort('Cost');
    const top = boxOf(head).top;
    const box = drawer.list.element();
    const scrolled = new Promise((done) => box.addEventListener('scroll', done, { once: true }));
    box.scrollTo(150, 180);
    await scrolled;
    expect([box.scrollLeft, box.scrollTop]).toEqual([150, 180]);
    expect(boxOf(head).top).toBeCloseTo(top, 0);
  });
});
