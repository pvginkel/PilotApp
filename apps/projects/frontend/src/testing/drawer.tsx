/**
 * The dashboard's drawer beside a view (items-drawer.tsx): `useDrawerSlots()`, the two slots of a view's
 * boxes it takes; `listOf()`, the drawer open on its list, and `readerOf()`, on the conversation it reads
 * (reader.tsx), each by its parts, on the data the test gives; and `dragLine()`, its divider dragged.
 */

import { useState, type ComponentProps, type ReactNode } from 'react';
import { vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { DrawerFrame, ItemsBody } from '@/components/dashboard/items-drawer';
import { ReaderBody } from '@/components/dashboard/reader';
import type { DrawerMoves } from '@/hooks/use-drawer';
import type { FocusMoves } from '@/hooks/use-focus';
import { PersonProvider } from '@/hooks/use-person';
import { UNSORTED } from '@/lib/dashboard/items';
import { readState } from '@/lib/dashboard/state';
import { boxOf } from 'pilot-ui/testing/boxes';
import { Dash } from '@/testing/dash';
import { WORDS } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';
import { person } from '@/testing/people';
import { readingOf, SPICES } from '@/testing/reader';

type Frame = ComponentProps<typeof DrawerFrame>;

/** The slots of a view's boxes (`Dash`, `ViewOn`, `HeadedView`) with the drawer open on `content` beside it, at half the window until its divider is dragged; closed on null. */
export function useDrawerSlots(content: ReactNode, { reads = false, onClose = () => undefined }: Partial<Pick<Frame, 'reads' | 'onClose'>> = {}) {
  const [body, setBody] = useState<HTMLElement | null>(null);
  return {
    bodyRef: setBody,
    drawer: content !== null && (
      <DrawerFrame body={body} reads={reads} onClose={onClose}>
        {content}
      </DrawerFrame>
    ),
  };
}

/** Drags a drag line by its middle `by` pixels across, rightwards the positive; `drop` false holds it there, for the test to let go. */
export async function dragLine(line: Locator, by: number, drop = true): Promise<void> {
  const { left, top, width, height } = boxOf(line);
  const [x, y] = [left + width / 2, top + height / 2];
  await userEvent.pointer([{ coords: { x, y }, keys: '[MouseLeft>]' }, { coords: { x: x + by / 2, y } }, { coords: { x: x + by, y } }]);
  if (drop) await userEvent.pointer('[/MouseLeft]');
}

/** What is done in the drawer, as calls a test reads. */
const newMoves = () =>
  ({
    toggle: vi.fn<DrawerMoves['toggle']>(),
    close: vi.fn<DrawerMoves['close']>(),
    list: vi.fn<DrawerMoves['list']>(),
    grain: vi.fn<DrawerMoves['grain']>(),
    open: vi.fn<DrawerMoves['open']>(),
    read: vi.fn<DrawerMoves['read']>(),
    select: vi.fn<DrawerMoves['select']>(),
    back: vi.fn<DrawerMoves['back']>(),
  }) satisfies DrawerMoves;

/** The ref of a box whose scroll no tab keeps, the same function always. */
const unkept = () => undefined;

// ------------------------------------------------------------------ the list

type List = ComponentProps<typeof ItemsBody>;

interface Listed extends Pick<List, 'words' | 'label' | 'items' | 'fetching' | 'failed'> {
  /** The view's state, as an address carries it, the drawer open. */
  state: string;
  /** What the view draws beside the drawer. */
  beside: ReactNode;
}

function ListOn({ state, beside, moves, ...list }: Listed & Pick<List, 'moves' | 'focus'>) {
  const [sorts, onSorts] = useState(UNSORTED);
  const slots = useDrawerSlots(<ItemsBody {...list} state={readState(state)} moves={moves} sorts={sorts} onSorts={onSorts} scrollRef={unkept} />, { onClose: moves.close });
  return <Dash {...slots}>{beside}</Dash>;
}

/**
 * The drawer open on the list of `items`, the sorts of its headings held as the page does; none until they
 * have come. `moves` and `focus` are told what is pressed, and `draw()` draws it on other data in place.
 */
export async function listOf(given: Partial<Listed>) {
  const moves = newMoves();
  const focus = { open: vi.fn<FocusMoves['open']>(), drop: vi.fn<FocusMoves['drop']>(), opening: false };
  let listed: Listed = { state: 't=all&by=project&m=cost.sum&col=none&d=items', words: WORDS, label: (_, value) => value ?? '(None)', items: undefined, fetching: false, failed: false, beside: null, ...given };
  const drawn = () => <ListOn {...listed} moves={moves} focus={focus} />;
  const screen = await mount(drawn());
  const part = (name: string) => screen.getByTestId(`dashboard.drawer.${name}`);
  const items = part('item');
  return {
    moves,
    focus,
    draw: async (next: Partial<Listed>) => {
      listed = { ...listed, ...next };
      await screen.rerender(drawn());
    },
    root: screen.getByTestId('dashboard.drawer'),
    divider: part('divider'),
    title: part('title'),
    count: part('count'),
    grain: part('grain'),
    back: part('back'),
    /** The box that scrolls. */
    list: part('list'),
    empty: part('empty'),
    items,
    names: part('item.name'),
    times: part('item.at'),
    /** The item named `name`. */
    item: (name: string) => items.filter({ has: page.getByTestId('dashboard.drawer.item.name').getByText(name, { exact: true }) }),
    /** The heading `name`, which sorts. */
    sort: (name: string) => part('sort').filter({ hasText: new RegExp(`^${name}[▲▼]?$`) }),
    /** What the list says of each item under the heading `name`, in its order. */
    column: (name: string): (string | null)[] => {
      const root = part('list').element();
      const at = Array.from(root.querySelectorAll('th'), (head) => head.textContent!.replace(/[▲▼]$/, '')).indexOf(name);
      if (at < 0) throw new Error(`The list has no column ${name}`);
      return Array.from(root.querySelectorAll('tbody tr'), (row) => row.children[at].textContent);
    },
  };
}

// ------------------------------------------------------------------ the conversation

type Body = ComponentProps<typeof ReaderBody>;
type Read = Pick<Body, 'name' | 'calls' | 'callsFailed' | 'reading' | 'texts' | 'busy' | 'failed' | 'selection'>;

/** The conversation's box, whose scroll no tab keeps: one object always, as `useReaderScroll` listens anew for another. */
const KEPT: Body['kept'] = { scrollRef: unkept, comesBack: false, returning: () => false };

type ReaderOnProps = Omit<Body, 'kept' | 'conversation'>;

/** Holds the call selected, one pressed in the reader, and one the test gives, `given`, as another object than the last. */
function ReaderOn({ selection: given, moves, ...body }: ReaderOnProps) {
  const [selection, setSelection] = useState(given);
  const [last, setLast] = useState(given);
  if (last !== given) {
    setLast(given);
    setSelection(given);
  }
  const select: DrawerMoves['select'] = (call, from) => {
    moves.select(call, from);
    setSelection({ call, from });
  };
  const slots = useDrawerSlots(<ReaderBody {...body} conversation="c1" selection={selection} moves={{ ...moves, select }} kept={KEPT} />, { reads: true, onClose: moves.close });
  return <Dash {...slots}>{null}</Dash>;
}

/**
 * The drawer open on a conversation, `SPICES` whole and none of its calls selected but for what the test
 * gives, read by `me`. A call pressed is selected, `moves` and `ask` told; `draw()` draws the conversation on
 * other data in place, a call selected elsewhere among them.
 */
export async function readerOf(given: Partial<Read> = {}, me = person()) {
  const moves = newMoves();
  const ask = vi.fn<Body['ask']>();
  const tab = own('reader');
  let read: Read = { ...SPICES, callsFailed: false, reading: readingOf(), busy: false, failed: false, selection: null, ...given };
  const drawn = () => (
    <PersonProvider value={me}>
      <ReaderOn {...read} tab={tab} moves={moves} ask={ask} />
    </PersonProvider>
  );
  const screen = await mount(drawn());
  const part = (name: string) => screen.getByTestId(`dashboard.reader.${name}`);
  const within = (name: string) => (root: Locator) => root.getByTestId(`dashboard.reader.${name}`);
  const conversation = part('conversation');
  const line = (name: string) => screen.css(`.rd-line[title="${name}"]`);
  const section = (name: string) => screen.css(`.rd-call[aria-label="${name}"]`);
  const bar = (name: string) => section(name).getByTestId('dashboard.reader.bar');
  const underTop = (element: Element) => element.getBoundingClientRect().top - boxOf(conversation).top;
  return {
    moves,
    ask,
    draw: async (next: Partial<Read>) => {
      read = { ...read, ...next };
      await screen.rerender(drawn());
    },
    unmount: () => screen.unmount(),
    divider: screen.getByTestId('dashboard.drawer.divider'),
    title: part('title'),
    facts: part('facts'),
    startedBy: part('started-by'),
    stopped: part('stopped'),
    cut: part('cut'),
    unread: part('unread'),
    rail: part('rail'),
    lines: part('rail.call'),
    days: part('rail.day'),
    waits: part('rail.wait'),
    /** The box the calls scroll in. */
    conversation,
    bars: part('bar'),
    /** What stands between two calls. */
    gaps: part('gap'),
    /** What stands under an opened text whose rest is yet to come. */
    rest: part('waits'),
    /** The rail's line of the call named `name`, "Call 4", its bar, and the texts under it. */
    line,
    bar,
    texts: (name: string) => section(name).getByTestId('dashboard.reader.call.texts'),
    // Of a rail's line, and of a bar.
    signs: (of: Locator) => of.getByTestId('dashboard.reader.rail.sign').elements().map((sign) => sign.getAttribute('title')),
    figures: within('bar.figure'),
    wrongs: (of: Locator) => of.getByTestId('dashboard.reader.bar.wrong').elements().map((wrong) => wrong.lastChild!.textContent),
    // Of a call's texts.
    messages: within('message'),
    results: within('result'),
    tools: within('tool'),
    harness: within('harness'),
    thinking: within('thinking'),
    // Of a message.
    words: within('message.text'),
    sender: within('message.sender'),
    toggle: within('toggle'),
    // Of a long text: the title that opens it, none over one that shows whole, and the fade at its foot.
    foldTitle: (block: Locator) => block.css('button.rd-head'),
    fade: within('fade'),
    /** The height a text takes, in the page's pixels, and whether it scrolls by itself. */
    foldBox: (block: Locator) => {
      const fold = within('fold')(block).element();
      const clip = fold.firstElementChild as HTMLElement;
      return { height: clip.offsetHeight, scrolls: [fold, clip].some((each) => /auto|scroll/.test(getComputedStyle(each).overflowY)) };
    },
    /** The calls selected, by the rail's line and by the bar, each by its name. */
    selected: () => ({
      lines: screen.css('.rd-line.sel').elements().map((each) => each.getAttribute('title')),
      bars: screen.css('.rd-bar.sel').elements().map((each) => each.closest('section')!.getAttribute('aria-label')),
    }),
    /** Where the top of `of` stands under the conversation's, in the window's pixels. */
    fromTop: (of: Locator) => underTop(of.element()),
    /** The same of where the call named `name` begins, the day and the wait before it over its bar. */
    beginsAt: (name: string) => {
      const call = section(name).element();
      const before = call.previousElementSibling;
      return underTop(before === null || before.matches('section') ? call : before);
    },
    /** Whether a line or a bar stands whole in sight in the box it scrolls in. */
    inSight: (of: Locator) => {
      const { top, bottom } = boxOf(of);
      const box = of.element().closest('.rd-rail, .rd-conversation')!.getBoundingClientRect();
      return top >= box.top - 1 && bottom <= box.bottom + 1;
    },
    /** Where the first `words` in the conversation stand under its top, and whether they are in sight there, under their call's bar and in no fold that cuts them off; none where nothing has them. */
    wordsAt: (words: string) => {
      const box = conversation.element();
      const texts = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
      while (texts.nextNode()) {
        const at = texts.currentNode.nodeValue!.indexOf(words);
        if (at < 0) continue;
        const range = document.createRange();
        range.setStart(texts.currentNode, at);
        range.setEnd(texts.currentNode, at + words.length);
        const { top, bottom } = range.getBoundingClientRect();
        const holder = texts.currentNode.parentElement!;
        const frame = box.getBoundingClientRect();
        const over = holder.closest('[data-call]')!.querySelector('.rd-bar')!.getBoundingClientRect().bottom;
        const under = Math.min(frame.bottom, holder.closest('.rd-clip.shut')?.getBoundingClientRect().bottom ?? Infinity);
        return { top: top - frame.top, inSight: bottom > top && top >= over - 1 && bottom <= under + 1 };
      }
      return null;
    },
  };
}
