/**
 * What holds a reload back (reload-hold.ts), over an app's pages in their frames, which are plain ones: what is written
 * in a field, what a page is saving, and the focus in a text field. That the real pages wait for it is
 * tests/shell/reloads.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { allPages, pageIn } from '@/lib/app-frames';
import { reloadHold } from '@/lib/reload-hold';
import { AppPage, insideOf } from '@/testing/app-page';

/** The page with a field of its own, and an app's frame, which shows or is out of view. */
async function drawn({ className }: { className?: string } = {}) {
  const screen = await render(
    <>
      <input aria-label="Handle" />
      <button type="button">Choose</button>
      <AppPage className={className} />
    </>,
  );
  const inside = await insideOf(screen.getByTitle('Harbour'));
  const app = pageIn(inside.element)!;
  const own = screen.getByLabelText('Handle').element() as HTMLInputElement;
  const other = screen.getByRole('button', { name: 'Choose' }).element() as HTMLElement;
  return { ...inside, app, own, other };
}

/** What holds the whole page's reload back, with nothing being saved. */
const ofAll = () => reloadHold(allPages(), false, false);

/** Puts `html` on a page, whose first element it gives. */
function put(page: Document, html: string): HTMLElement {
  page.body.insertAdjacentHTML('beforeend', html);
  return page.body.lastElementChild as HTMLElement;
}

describe('Words', () => {
  test('hold back a reload that takes their page, in a frame out of view too, and no other app’s', async () => {
    const { app, field, own } = await drawn({ className: 'app-frame away' });
    expect(ofAll()).toBeNull();

    field.value = 'Rain at noon';
    expect(ofAll()).toBe('words');
    expect(reloadHold([app], false, false)).toBe('words');
    expect(reloadHold([document], false, false)).toBeNull();

    field.value = ' \n';
    expect(ofAll()).toBeNull();
    own.value = 'ada';
    expect(ofAll()).toBe('words');
    expect(reloadHold([app], false, false)).toBeNull();
  });

  test.each([
    ['a text area', '<textarea>Rain</textarea>', 'words'],
    ['a field for an address', '<input type="url" value="/ships/7">', 'words'],
    ['an editor', '<div contenteditable>Rain</div>', 'words'],
    ['a field that has them again after a reload', '<textarea data-survives-reload>Rain</textarea>', null],
    ['a control that takes none', '<input type="checkbox" value="Rain">', null],
  ])('in %s', async (_, html, held) => {
    const { app } = await drawn();
    put(app, html);
    expect(ofAll()).toBe(held);
  });

  test('in a frame inside an app’s are not looked for', async () => {
    const { app } = await drawn();
    const inner = put(app, '<iframe srcdoc="<textarea>Rain</textarea>"></iframe>') as HTMLIFrameElement;
    await expect.poll(() => inner.contentDocument?.querySelector('textarea')?.value).toBe('Rain');
    expect(ofAll()).toBeNull();
  });
});

describe('The focus', () => {
  test('in a text field holds back every reload, whichever page it is on, but as the tab comes back into view', async () => {
    const { app, field, own, other, button } = await drawn();
    for (const typedIn of [field, own]) {
      typedIn.focus();
      for (const pages of [allPages(), [app], [document]]) expect(reloadHold(pages, false, false)).toBe('focus');
      expect(reloadHold(allPages(), false, true)).toBeNull();
    }
    for (const pressed of [other, button]) {
      pressed.focus();
      expect(ofAll()).toBeNull();
    }
  });

  test('in a frame inside an app’s does too, whatever has it there', async () => {
    const { app, other } = await drawn();
    const inner = put(app, '<iframe srcdoc="<button>Zoom</button>"></iframe>') as HTMLIFrameElement;
    await expect.poll(() => inner.contentDocument?.querySelector('button')).toBeTruthy();
    inner.contentDocument!.querySelector('button')!.focus();
    expect(ofAll()).toBe('focus');
    other.focus();
    expect(ofAll()).toBeNull();
  });
});

test('What is being saved holds back a reload, as the tab comes back into view too, and words are what it says first', async () => {
  const { field } = await drawn();
  field.focus();
  expect(reloadHold(allPages(), true, false)).toBe('saving');
  expect(reloadHold(allPages(), true, true)).toBe('saving');
  field.value = 'Rain';
  expect(reloadHold(allPages(), true, true)).toBe('words');
});
