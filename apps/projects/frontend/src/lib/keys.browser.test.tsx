/**
 * The app's keys (F110): Esc closes the top-most open thing, one per press, by the layer each
 * stands in, the app's own parts among the library's, and, within one, the last opened first
 * (ui-conventions.md, "Keys").
 */

import { useState } from 'react';
import { describe, expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { LAYERS, useEscape } from 'pilot-ui';
import { APP_LAYERS } from '@/lib/keys';
import { mount } from '@/testing/mount';

const ALL_LAYERS = { ...LAYERS, ...APP_LAYERS };
type Layer = keyof typeof ALL_LAYERS;

/** A thing that opens, in its layer: a layer's second one is named after it with a mark, "menu*". */
type Thing = Layer | `${Layer}*`;

const layerOf = (thing: Thing) => ALL_LAYERS[thing.replace('*', '') as Layer];

function Opened({ thing, onClose }: { thing: Thing; onClose: () => void }) {
  useEscape(layerOf(thing), true, onClose);
  return <li>{thing}</li>;
}

/** Each of `things` opened by its button. */
function Page({ things }: { things: readonly Thing[] }) {
  const [open, setOpen] = useState<readonly Thing[]>([]);
  return (
    <>
      {things.map((thing) => (
        <button key={thing} type="button" onClick={() => setOpen((now) => [...now, thing])}>
          {thing}
        </button>
      ))}
      <ul>
        {open.map((thing) => (
          <Opened key={thing} thing={thing} onClose={() => setOpen((now) => now.filter((each) => each !== thing))} />
        ))}
      </ul>
    </>
  );
}

const BOTTOM_TO_TOP: readonly Thing[] = ['console', 'drawer', 'sheet', 'popover', 'reference', 'menu', 'dialog'];
const TOP_TO_BOTTOM = [...BOTTOM_TO_TOP].reverse();

describe('Esc closes the top-most open thing, one per press:', () => {
  for (const { what, opened, closed } of [
    { what: 'a dialog over a menu that stood open', opened: ['menu', 'dialog'], closed: ['dialog', 'menu'] },
    { what: 'a session log’s popover before the dashboard’s drawer, opened first', opened: ['sheet', 'drawer'], closed: ['sheet', 'drawer'] },
    { what: 'a session log’s popover before the dashboard’s drawer, opened last', opened: ['drawer', 'sheet'], closed: ['sheet', 'drawer'] },
    { what: 'a dialog before Other’s console, which lies under everything', opened: ['console', 'dialog'], closed: ['dialog', 'console'] },
    { what: 'of a layer’s two, the last opened', opened: ['menu', 'menu*'], closed: ['menu*', 'menu'] },
    { what: 'every layer in its order, opened from the lowest', opened: BOTTOM_TO_TOP, closed: TOP_TO_BOTTOM },
    { what: 'every layer in its order, opened from the highest', opened: TOP_TO_BOTTOM, closed: TOP_TO_BOTTOM },
  ] satisfies { what: string; opened: readonly Thing[]; closed: readonly Thing[] }[]) {
    test(what, async () => {
      const screen = await mount(<Page things={opened} />);
      const things = () => screen.getByRole('listitem').elements().map((item) => item.textContent);
      for (const thing of opened) (screen.getByRole('button', { name: thing }).element() as HTMLElement).click();
      await expect.poll(things).toEqual(opened);

      for (const [index, thing] of closed.entries()) {
        await userEvent.keyboard('{Escape}');
        const left = opened.filter((each) => !(closed.slice(0, index + 1) as readonly Thing[]).includes(each));
        await expect.poll(things, { message: `after ${thing}` }).toEqual(left);
      }
    });
  }
});
