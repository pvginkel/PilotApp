/**
 * The history of a router in a frame, by what an app does with Back. The shell's end is functions of the test's
 * own, which tell what they were called with and never answer: what the shell says is what a test says it does.
 */

import { expect, test } from 'vitest';
import type { RouterHistory } from '@tanstack/react-router';
import { place } from '../tests/place';
import { frameHistory } from './history';
import type { Link, Move, Place, Step } from './words';

/** A history that begins at a place, with what the shell is told and what the router hears. */
function started(over: Partial<Place> = {}) {
  const told: (Move | Step | Link)[] = [];
  const tell = (said: Move | Step | Link) => {
    told.push(said);
    return new Promise<never>(() => {});
  };
  const { history, arrival, take } = frameHistory({ move: tell, go: tell, follow: tell }, '/harbour', place(over));
  const heard: Parameters<RouterHistory['notify']>[0][] = [];
  history.subscribe(({ action }) => heard.push(action));
  return { history, arrival, take, told, heard };
}

/** What an app put into the state of the entry that shows, without what the router keeps there. */
const noteAt = ({ location }: RouterHistory) => Object.fromEntries(Object.entries(location.state).filter(([name]) => name !== 'key' && !name.startsWith('__TSR_')));

const keyAt = ({ location }: RouterHistory) => location.state.__TSR_key!;
const indexAt = ({ location }: RouterHistory) => location.state.__TSR_index;

test('A history begins at the place that the shell told, with the entry’s note, its key and its index', () => {
  const { history, arrival, told } = started({ href: '/harbour/ships?by=mast#deck', note: { deck: 2 } });

  expect(history.location).toEqual({
    href: '/harbour/ships?by=mast#deck',
    pathname: '/harbour/ships',
    search: '?by=mast',
    hash: '#deck',
    state: { deck: 2, key: 'ships', __TSR_key: 'ships', __TSR_index: 7 },
  });
  expect(arrival()).toBe('opened');
  expect(told).toEqual([]);
});

test('A move is there at once, and the shell is told of it, by the last move of its own that the frame knew', () => {
  const { history, arrival, told, heard } = started();

  history.push('/harbour/ships/7', { deck: 2 });

  expect(history.location.pathname).toBe('/harbour/ships/7');
  expect(noteAt(history)).toEqual({ deck: 2 });
  expect(indexAt(history)).toBe(8);
  expect(arrival()).toBe('moved');
  expect(heard).toEqual([{ type: 'PUSH' }]);
  expect(told).toEqual([{ known: 4, adds: true, href: '/harbour/ships/7', note: { deck: 2 }, key: keyAt(history) }]);
  expect(keyAt(history)).not.toBe('ships');
});

test('The home goes under an address that was opened cold, by three moves in one go, which stay three', () => {
  const { history, told } = started({ href: '/harbour/ships/7/log', index: 0 });

  history.replace('/harbour', {});
  history.flush();
  history.push('/harbour/ships/7', { overHome: true });
  history.push('/harbour/ships/7/log', { views: ['log'] });

  expect(told).toEqual([
    { known: 4, adds: false, href: '/harbour', note: {}, key: expect.any(String) },
    { known: 4, adds: true, href: '/harbour/ships/7', note: { overHome: true }, key: expect.any(String) },
    { known: 4, adds: true, href: '/harbour/ships/7/log', note: { views: ['log'] }, key: keyAt(history) },
  ]);
  expect(new Set(told.map((move) => (move as Move).key)).size).toBe(3);
  expect(indexAt(history)).toBe(2);
});

test('Several entries back in one go: the app stays where it is until it is there, and acts then', () => {
  const { history, arrival, take, told, heard } = started({ href: '/harbour/ships/9', index: 7 });
  history.subscribe(({ location, action }) => {
    if (action.type === 'GO' && location.state.__TSR_index === 5) history.replace('/harbour/ships/9', { overHome: true });
  });

  history.go(-2);

  expect(history.location.href).toBe('/harbour/ships/9');
  expect(heard).toEqual([]);
  expect(told).toEqual([{ known: 4, entries: -2 }]);

  take(place({ move: 5, href: '/harbour/ships/7', key: 'seven', note: { overHome: true }, index: 5, arrival: 'returned' }));

  expect(heard).toEqual([{ type: 'GO', index: -2 }, { type: 'REPLACE' }]);
  expect(told[1]).toEqual({ known: 5, adds: false, href: '/harbour/ships/9', note: { overHome: true }, key: keyAt(history) });
  expect(indexAt(history)).toBe(5);
  expect(arrival()).toBe('moved');
});

test('Back and forward are a step each, by the last move that the frame knew', () => {
  const { history, take, told } = started();

  history.back();
  take(place({ move: 5, key: 'home', index: 6, arrival: 'returned' }));
  history.forward();

  expect(told).toEqual([
    { known: 4, entries: -1 },
    { known: 5, entries: 1 },
  ]);
});

test('A second entry at the same address has another note, and Back from it finds the first’s', () => {
  const { history, arrival, take, told } = started({ note: { overList: true } });

  // As an app writes it: over all that the entry had.
  history.push(history.location.href, { ...history.location.state, picker: true });

  expect(told).toEqual([{ known: 4, adds: true, href: '/harbour/ships', note: { overList: true, picker: true }, key: keyAt(history) }]);

  take(place({ move: 5, note: { overList: true }, arrival: 'returned' }));

  expect(noteAt(history)).toEqual({ overList: true });
  expect(keyAt(history)).toBe('ships');
  expect(indexAt(history)).toBe(7);
  expect(arrival()).toBe('returned');
});

test('The note of the entry that is there can be another, at the same address and in the same place', () => {
  const { history, told, heard } = started({ note: { overHome: true } });

  history.replace(history.location.href, { ...history.location.state, tab: 'log' });

  expect(told).toEqual([{ known: 4, adds: false, href: '/harbour/ships', note: { overHome: true, tab: 'log' }, key: keyAt(history) }]);
  expect(heard).toEqual([{ type: 'REPLACE' }]);
  expect(indexAt(history)).toBe(7);
});

test('An entry that an app never wrote to has an empty note, whatever the page showed before it', () => {
  const { history, take, heard } = started({ note: { overHome: true } });

  take(place({ move: 5, href: '/harbour', key: 'pressed', index: 8, arrival: 'moved' }));

  expect(noteAt(history)).toEqual({});
  expect(indexAt(history)).toBe(8);
  expect(heard).toEqual([{ type: 'PUSH' }]);
});

test('An address typed into the open page is known as one, at each return too, until the app writes there', () => {
  const { history, arrival, take } = started();

  take(place({ move: 5, key: 'typed', index: 8, arrival: 'typed' }));
  expect(arrival()).toBe('typed');
  history.push('/harbour', {});
  take(place({ move: 6, key: 'typed', index: 8, arrival: 'typed' }));
  expect(arrival()).toBe('typed');

  history.replace('/harbour/ships', { overHome: true });

  expect(arrival()).toBe('moved');
});

test('A page that was loaded again finds the entry by the same key, with its note', () => {
  const { history, told } = started({ note: { document: 'log' } });
  history.replace('/harbour/ships/7', { document: 'log' });
  const { key, note, href } = told[0] as Move;

  const again = started({ href, note, key, arrival: 'reloaded' });

  expect(again.arrival()).toBe('reloaded');
  expect(again.history.location).toEqual(history.location);
});

test.each([
  '/harbour/?q=a%20b&to=c+d#fleet/{"from":[1,"é"],"by":"mast & sail"}',
  '/harbour/ships/kr%C3%B8yer?x=%2F#a#b?c',
  '/harbour#',
])('The address %s stays as it was written, both ways', (href) => {
  const { history, take, told } = started({ href });
  expect(history.location.href).toBe(href);

  history.push('/harbour', {});
  history.push(href, {});
  expect((told[1] as Move).href).toBe(href);

  history.push('/harbour', {});
  take(place({ move: 5, key: 'again', href }));
  expect(history.location.href).toBe(href);
});

test('A link’s address is the shell’s, and none leads to another site', () => {
  const { history } = started();

  expect(history.createHref('/harbour/ships/7?by=mast#deck')).toBe('/harbour/ships/7?by=mast#deck');
  expect(history.createHref('//example.org/ships')).toBe('/example.org/ships');
});

test('A move that crossed one of the shell’s is undone, and the next goes by the new place', () => {
  const { history, take, told, heard } = started();

  history.push('/harbour/ships/7', {});
  // The person went Back before the shell had heard of it, so it was dropped.
  take(place({ move: 5, href: '/harbour', key: 'home', index: 6, arrival: 'returned' }));

  expect(history.location.href).toBe('/harbour');
  expect(indexAt(history)).toBe(6);
  expect(heard.at(-1)).toEqual({ type: 'GO', index: -2 });

  history.push('/harbour/ships/9', {});
  expect(told.map(({ known }) => known)).toEqual([4, 5]);
  expect(indexAt(history)).toBe(7);
});

test('A place that comes late, or a second time, undoes nothing newer', () => {
  const { history, arrival, take, heard } = started();

  take(place({ move: 6, href: '/harbour/ships/9', key: 'nine', index: 9, arrival: 'moved' }));
  take(place({ move: 5, href: '/harbour/ships/7', key: 'seven', index: 8, arrival: 'returned' }));
  expect(history.location.href).toBe('/harbour/ships/9');

  history.push('/harbour/ships/9/log', {});
  take(place({ move: 6, href: '/harbour/ships/9', key: 'nine', index: 9, arrival: 'returned' }));

  expect(history.location.href).toBe('/harbour/ships/9/log');
  expect(arrival()).toBe('moved');
  expect(heard).toEqual([{ type: 'PUSH' }, { type: 'PUSH' }]);
});

test('A frame shown again where it is stays as it is, and knows the new move and how the person came', () => {
  const { history, arrival, take, told, heard } = started();

  take(place({ move: 9, arrival: 'returned' }));

  expect(heard).toEqual([]);
  expect(arrival()).toBe('returned');

  history.push('/harbour', {});
  expect(told[0].known).toBe(9);
});

test('A frame that moved while it was hidden goes back to its place as it is shown again', () => {
  const { history, take, heard } = started();
  // The shell drops what a hidden frame asks.
  history.push('/harbour/ships/7', { deck: 2 });

  take(place({ move: 5, arrival: 'returned' }));

  expect(history.location.href).toBe('/harbour/ships');
  expect(noteAt(history)).toEqual({});
  expect(heard.at(-1)).toEqual({ type: 'GO', index: -1 });
});

test('A link out of the app leads the shell there, as an addition or in place, and the app stays where it is', () => {
  const { history, arrival, take, told } = started();
  const { location } = history;

  history.push('/lighthouse/lamp?by=night#log/{"line": 3}', { deck: 2 });
  history.replace('/harbours', {});

  expect(told).toEqual([
    { known: 4, adds: true, href: '/lighthouse/lamp?by=night#log/{"line": 3}' },
    { known: 4, adds: false, href: '/harbours' },
  ]);
  expect(history.location).toEqual(location);
  expect(arrival()).toBe('opened');

  // Back from there finds the app where it was.
  take(place({ move: 6, arrival: 'returned' }));
  expect(history.location).toEqual(location);
});
