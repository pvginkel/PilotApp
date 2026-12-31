/**
 * The history of a router in a frame, in place of the browser's, which is the shell's alone. The frame's own page
 * adds nothing to it and never changes its address.
 *
 * A move is in the router at once, and the shell hears of it a message later. Several in one go are as many moves of
 * the shell's too, in their order, so nothing has to be flushed between them. Nobody waits for an answer: a move that
 * the shell drops is undone by the place that the frame hears. A step back or forward is the shell's to make, and
 * leaves the router where it is until its place comes.
 *
 * An address is the shell's, so that a link opens the shell in a new tab. The shell alone goes to one that isn't the
 * app's, and leaves the router where it is. The state of an entry is its note, beside what the router keeps there of
 * its own: the entry's key, which goes along with the note, and its index. It has no blockers, by which a router
 * holds a move back.
 */

import { createHistory, createMemoryHistory, type RouterHistory } from '@tanstack/react-router';
import type { RemoteProxy } from 'penpal';
import { keptAsWritten } from './as-written';
import { isUnder } from './routes';
import type { Arrival, Move, Note, Place, ShellWords } from './words';

type Location = RouterHistory['location'];

interface FrameHistory {
  history: RouterHistory;
  /** How the person came to the entry that the history is at now. */
  arrival: () => Arrival;
  /** Takes a place that the shell told, unless one as new is known. */
  take: (place: Place) => void;
}

/** Has the router's own way to write an address, which its package gives out by a history alone. */
const { createHref } = createMemoryHistory();

/** An address in its parts, by the router's own way to read one. */
function locationOf(href: string, state: Location['state']): Location {
  const { location } = createMemoryHistory({ initialEntries: [href] });
  return { ...location, state };
}

/** What the router keeps of its own in the state of an entry, all else in it being the note. */
const ROUTERS_OWN = ['key', '__TSR_key', '__TSR_index'];

const noteIn = (state: Location['state']): Note => Object.fromEntries(Object.entries(state).filter(([name]) => !ROUTERS_OWN.includes(name)));

const placed = ({ href, note, key, index }: Place): Location => locationOf(href, { ...note, key, __TSR_key: key, __TSR_index: index });

/**
 * The history of the app at `address`, which begins at `first`, the place where the shell welcomes the frame, and
 * tells `shell` of each move.
 */
export function frameHistory(shell: Pick<RemoteProxy<ShellWords>, 'move' | 'go' | 'follow'>, address: string, first: Place): FrameHistory {
  let known = first.move;
  let arrival = first.arrival;
  let location = placed(first);

  const moves = (adds: boolean) => (href: string, state: Location['state']) => {
    const to = locationOf(href, state);
    if (!isUnder(address, to.href)) {
      void shell.follow({ known, adds, href: to.href });
      return;
    }
    location = to;
    arrival = 'moved';
    // The router has named the entry already.
    const move: Move = { known, adds, href: location.href, note: noteIn(state), key: state.__TSR_key! };
    void shell.move(move);
  };
  const go = (entries: number) => void shell.go({ known, entries });

  const history = createHistory({
    getLocation: () => location,
    // The browser counts the entries of a page and its frames together.
    getLength: () => window.history.length,
    pushState: moves(true),
    replaceState: moves(false),
    go,
    back: () => go(-1),
    forward: () => go(1),
    createHref,
    notifyOnIndexChange: false,
  });

  const take = (told: Place): void => {
    if (told.move <= known) return;
    known = told.move;
    arrival = told.arrival;
    const { __TSR_key: key, __TSR_index: index } = location.state;
    // The frame is there already, as one that was hidden and is shown again.
    if (told.key === key) return;
    location = placed(told);
    history.notify(told.arrival === 'returned' ? { type: 'GO', index: told.index - index } : { type: 'PUSH' });
  };

  return { history: keptAsWritten(history), arrival: () => arrival, take };
}
