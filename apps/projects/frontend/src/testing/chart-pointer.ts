/**
 * The mouse over a chart of the dashboard's: a place on a series' plot in the window's pixels, and the
 * frames that draw what a move of it brought; the pointer's panel, its heads and its lines as text; and
 * what the view's card changes but what is drawn by hand.
 */

import { onTestFinished } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';

interface Spot {
  x: number;
  y: number;
}

const surface = page.getByTestId('dashboard.series.surface');
const tip = page.getByTestId('dashboard.tip');

/** The place `at` of the plot, `count` points across it, `under` its top: in whole pixels, as a mouse stands. */
export function placeOn(at: number, count: number, under = 120): Spot {
  const { left, top, width } = boxOf(surface);
  return { x: Math.round(left + (at * width) / count), y: Math.round(top + under) };
}

/** The mouse's way from `from` to `to`, in as many `steps`. */
const way = (from: Spot, to: Spot, steps = 5) => Array.from({ length: steps }, (_, step) => ({ coords: { x: from.x + ((to.x - from.x) * (step + 1)) / steps, y: from.y + ((to.y - from.y) * (step + 1)) / steps } }));

/** The next two frames: a move is handled as one begins, and what it draws by hand stands by the end of the next. */
export const frames = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));

/** The mouse at `at`, no button of it held, once the page has drawn what follows it. */
export async function pointAt(at: Spot): Promise<void> {
  await userEvent.pointer({ coords: at });
  await frames();
}

/** The mouse's `button` pressed at the first of `spots` and held over the others, each on a way of its own, once the page has drawn it there. */
export async function drag([from, ...spots]: readonly Spot[], button: 'Left' | 'Right' = 'Left'): Promise<void> {
  await userEvent.pointer([{ coords: from }, { coords: from, keys: `[Mouse${button}>]` }]);
  await dragOn([from, ...spots]);
}

/** The mouse, a button of it held, from the first of `spots` over the others. */
export async function dragOn(spots: readonly Spot[]): Promise<void> {
  await userEvent.pointer(spots.slice(1).flatMap((to, index) => way(spots[index], to)));
  await frames();
}

/** The mouse's `button` let go where it stands. */
export async function letGo(button: 'Left' | 'Right' = 'Left'): Promise<void> {
  await userEvent.pointer(`[/Mouse${button}]`);
  await frames();
}

/** The heads of the pointer's panel. */
export const tipHeads = () => textsOf(tip.css('.t'));

/** The other lines of the pointer's panel: a figure or an event "name: words", after `>` the one the pointer is on, in brackets an event the chart does not draw; and a marker and a note as they are. */
export const tipLines = () =>
  tip
    .css('.r, .marker, .note')
    .elements()
    .map((line) => {
      const [name, words] = Array.from(line.children, (part) => part.textContent);
      const said = line.children.length === 0 ? line.textContent : `${name}: ${words}`;
      return line.classList.contains('off') ? `(${said})` : `${line.classList.contains('on') ? '> ' : ''}${said}`;
    });

/** Counts from the call on what changes of the view's card but in the nodes of the test ids `byHand`, which are drawn by hand; read by the answer. */
export function changesOfCard(byHand: readonly string[]): () => number {
  const nodes = byHand.map((id) => `[data-testid="${id}"]`).join(', ');
  let changes = 0;
  const count = (records: MutationRecord[]) => {
    changes += records.filter(({ target }) => !(target instanceof Element && target.closest(nodes) !== null)).length;
  };
  const observer = new MutationObserver(count);
  observer.observe(page.getByTestId('dashboard.card').element(), { subtree: true, childList: true, attributes: true, characterData: true });
  onTestFinished(() => observer.disconnect());
  return () => {
    count(observer.takeRecords());
    return changes;
  };
}
