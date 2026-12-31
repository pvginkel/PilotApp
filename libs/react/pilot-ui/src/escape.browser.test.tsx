/**
 * Esc (F110, escape.ts): it closes the top-most open thing, one per press, by the layer that each stands in, a
 * page's own parts among the library's, and within one the last opened first. It is not heard in a text field
 * nor with a modifier held, and passes over what is out of view (F160.5), but for what stands over the page.
 */

import { useEffect, useState } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { InView, isPageKey, LAYERS, useAnythingOpen, useEscape } from './escape';

/** The things of a page: the library's four, a lantern between two of them, and a bell over them all. */
const THINGS = { ...LAYERS, lantern: LAYERS.popover + 1, bell: LAYERS.dialog + 1 };
type Name = keyof typeof THINGS;

function Thing({ name, onClosed }: { name: Name; onClosed: () => void }) {
  const [open, setOpen] = useState(false);
  useEscape(THINGS[name], open, () => {
    setOpen(false);
    onClosed();
  });
  return (
    <button type="button" aria-pressed={open} onClick={() => setOpen(true)}>
      {name}
    </button>
  );
}

const closed: Name[] = [];
const things = (...names: Name[]) => names.map((name) => <Thing key={name} name={name} onClosed={() => closed.push(name)} />);

/** Which things Esc closes, a press each, on a page of them opened in their order. */
async function closedBy(presses: number, opened: Name[], page = <>{things(...opened)}</>) {
  closed.length = 0;
  const screen = await render(page);
  for (const name of opened) await screen.getByRole('button', { name }).click();
  for (let press = 0; press < presses; press++) await userEvent.keyboard('{Escape}');
  await screen.unmount();
  return [...closed];
}

const IN_ORDER: Name[] = ['sheet', 'popover', 'lantern', 'menu', 'dialog', 'bell'];

describe('Esc', () => {
  test('closes the highest of what is open, one per press, whatever opened first, a page’s own parts where the page put them', async () => {
    const down = [...IN_ORDER].reverse();
    expect(await closedBy(6, IN_ORDER)).toEqual(down);
    expect(await closedBy(6, down)).toEqual(down);
    expect(await closedBy(1, ['menu', 'popover'])).toEqual(['menu']);
  });

  test('closes of one layer’s things the last opened first', async () => {
    const [first, second] = [vi.fn(), vi.fn()];
    function Menus() {
      useEscape(LAYERS.menu, true, first);
      const [open, setOpen] = useState(true);
      useEscape(LAYERS.menu, open, () => {
        setOpen(false);
        second();
      });
      return null;
    }
    await render(<Menus />);
    await userEvent.keyboard('{Escape}');
    expect([first, second].map(({ mock }) => mock.calls.length)).toEqual([0, 1]);
    await userEvent.keyboard('{Escape}');
    expect([first, second].map(({ mock }) => mock.calls.length)).toEqual([1, 1]);
  });

  test('is taken by what it closes, and is the browser’s own where nothing is open', async () => {
    const taken: boolean[] = [];
    const heard = (event: KeyboardEvent) => taken.push(event.defaultPrevented);
    window.addEventListener('keydown', heard);
    try {
      expect(await closedBy(2, ['menu'])).toEqual(['menu']);
    } finally {
      window.removeEventListener('keydown', heard);
    }
    expect(taken).toEqual([true, false]);
  });

  test('is not heard in a text field, nor with a modifier held; on a slider it is', async () => {
    closed.length = 0;
    const screen = await render(
      <>
        {things('menu')}
        <input aria-label="Name" />
        <textarea aria-label="Words" />
        <p contentEditable suppressContentEditableWarning>
          Notes
        </p>
        <input type="range" aria-label="Size" />
      </>,
    );
    await screen.getByRole('button', { name: 'menu' }).click();
    for (const field of [screen.getByLabelText('Name'), screen.getByLabelText('Words'), screen.getByText('Notes')]) {
      await field.click();
      await userEvent.keyboard('{Escape}');
    }
    await screen.getByRole('button', { name: 'menu' }).click();
    for (const modifier of ['Control', 'Alt', 'Meta']) await userEvent.keyboard(`{${modifier}>}{Escape}{/${modifier}}`);
    expect(closed).toEqual([]);
    (screen.getByLabelText('Size').element() as HTMLElement).focus();
    await userEvent.keyboard('{Escape}');
    expect(closed).toEqual(['menu']);
  });

  test('passes over what is open out of view until that is in view again, but not over a dialog nor what stands over one', async () => {
    const page = (shown: boolean) => (
      <>
        <InView value={shown}>{things('menu', 'dialog', 'bell')}</InView>
        {things('sheet')}
      </>
    );
    closed.length = 0;
    const screen = await render(page(true));
    for (const name of ['sheet', 'menu', 'dialog', 'bell']) await screen.getByRole('button', { name }).click();
    await screen.rerender(page(false));
    await userEvent.keyboard('{Escape}{Escape}{Escape}{Escape}');
    expect(closed).toEqual(['bell', 'dialog', 'sheet']);
    await screen.rerender(page(true));
    await userEvent.keyboard('{Escape}');
    expect(closed).toEqual(['bell', 'dialog', 'sheet', 'menu']);
  });
});

test('a page hears whether anything of its own is open, from the first thing opened to the last closed', async () => {
  const heard: boolean[] = [];
  function Watch() {
    const open = useAnythingOpen();
    useEffect(() => void heard.push(open), [open]);
    return null;
  }
  const screen = await render(
    <>
      <Watch />
      {things('menu', 'dialog')}
    </>,
  );
  // Strict mode runs an effect twice as it begins.
  heard.length = 0;
  for (const name of ['menu', 'dialog']) await screen.getByRole('button', { name }).click();
  await userEvent.keyboard('{Escape}');
  expect(heard).toEqual([true]);
  await userEvent.keyboard('{Escape}');
  expect(heard).toEqual([true, false]);
});

/** Whether a key pressed on an element, which `into` takes, is its page's. */
function pressed(on: HTMLElement, init: KeyboardEventInit = {}, into = document.body): boolean | null {
  into.append(on);
  let said = null;
  on.addEventListener('keydown', (event) => (said = isPageKey(event)));
  on.dispatchEvent(new KeyboardEvent('keydown', { key: '?', ...init }));
  return said;
}

test('a key is the page’s outside a text field and with no modifier held', () => {
  const checkbox = Object.assign(document.createElement('input'), { type: 'checkbox' });
  expect([pressed(document.createElement('p')), pressed(checkbox)]).toEqual([true, true]);
  expect([pressed(document.createElement('input')), pressed(document.createElement('textarea'))]).toEqual([false, false]);
  expect([{ ctrlKey: true }, { metaKey: true }, { altKey: true }, { shiftKey: true }].map((held) => pressed(document.createElement('p'), held))).toEqual([false, false, false, true]);
});

test('a text field in a frame is one too, whose elements are of its own page’s types', () => {
  const frame = document.createElement('iframe');
  document.body.append(frame);
  const inside = frame.contentDocument!;
  const input = (type: string) => Object.assign(inside.createElement('input'), { type });
  const notes = Object.assign(inside.createElement('p'), { contentEditable: 'true' });
  expect(input('text')).not.toBeInstanceOf(HTMLElement);
  expect([input('text'), inside.createElement('textarea'), notes].map((field) => pressed(field, {}, inside.body))).toEqual([false, false, false]);
  expect([inside.createElement('p'), input('checkbox')].map((other) => pressed(other, {}, inside.body))).toEqual([true, true]);
});
