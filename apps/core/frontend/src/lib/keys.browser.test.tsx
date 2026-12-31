/**
 * The page's keys (keys.ts; F110): `?` asks for the list of keys, and what a person presses in an app's frame is heard
 * here where the app has no use for it. In which order Esc closes things is pilot-ui's escape.browser.test.tsx's, and
 * the two pages together are tests/shell/keys.spec.ts's.
 */

import { useState } from 'react';
import { LAYERS, useEscape } from 'pilot-ui';
import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { hearKeysOf, KEYS_LAYER, useKeysListKey } from '@/lib/keys';
import { AppPage, insideOf } from '@/testing/app-page';

/** The shell with a dialog open, `onKeysList` called by `?`. */
function Shell({ onKeysList, onClosed = () => {} }: { onKeysList: () => void; onClosed?: (what: string) => void }) {
  useKeysListKey(onKeysList);
  const [open, setOpen] = useState(['dialog', 'keys']);
  const close = (what: string) => () => {
    setOpen((open) => open.filter((each) => each !== what));
    onClosed(what);
  };
  useEscape(KEYS_LAYER, open.includes('keys'), close('keys'));
  useEscape(LAYERS.dialog, open.includes('dialog'), close('dialog'));
  return <input aria-label="Name" />;
}

describe('?', () => {
  test('asks for the keys list, but not with a modifier held, nor in a text field', async () => {
    const onKeysList = vi.fn();
    const screen = await render(<Shell onKeysList={onKeysList} />);
    for (const modifier of ['Control', 'Alt', 'Meta']) await userEvent.keyboard(`{${modifier}>}?{/${modifier}}`);
    await userEvent.type(screen.getByLabelText('Name'), '?');
    expect(onKeysList).not.toHaveBeenCalled();
    (document.activeElement as HTMLElement).blur();
    await userEvent.keyboard('?');
    expect(onKeysList).toHaveBeenCalledOnce();
  });
});

test('Esc closes the list of keys before another dialog, whichever opened last', async () => {
  const closed: string[] = [];
  await render(<Shell onKeysList={() => {}} onClosed={(what) => closed.push(what)} />);
  await userEvent.keyboard('{Escape}');
  await userEvent.keyboard('{Escape}');
  expect(closed).toEqual(['keys', 'dialog']);
});

describe('A key in an app’s frame', () => {
  async function drawn() {
    const [onKeysList, onClosed] = [vi.fn(), vi.fn()];
    const screen = await render(
      <>
        <Shell onKeysList={onKeysList} onClosed={onClosed} />
        <AppPage />
      </>,
    );
    const inside = await insideOf(screen.getByTitle('Harbour'));
    hearKeysOf(inside.window);
    return { ...inside, onKeysList, onClosed };
  }

  test('is the shell’s where the app leaves it: ? opens the list and Esc closes what is on top, once a press', async () => {
    const { button, window: app, onKeysList, onClosed } = await drawn();
    // The page connects again in the same window.
    hearKeysOf(app);
    button.focus();
    await userEvent.keyboard('?');
    expect(onKeysList).toHaveBeenCalledOnce();
    await userEvent.keyboard('{Escape}');
    expect(onClosed.mock.calls).toEqual([['keys']]);
  });

  test('is the app’s where it used it, in a text field, with a modifier held, and any other', async () => {
    const { button, field, onKeysList, onClosed } = await drawn();
    const heard = vi.fn();
    document.addEventListener('keydown', heard);
    try {
      field.focus();
      await userEvent.keyboard('?{Escape}');
      expect(field.value).toBe('?');
      button.focus();
      await userEvent.keyboard('{Control>}?{/Control}{Alt>}{Escape}{/Alt}a{ArrowDown}');
      field.ownerDocument.addEventListener('keydown', (event) => event.preventDefault());
      await userEvent.keyboard('?{Escape}');
    } finally {
      document.removeEventListener('keydown', heard);
    }
    expect([heard, onKeysList, onClosed].map(({ mock }) => mock.calls.length)).toEqual([0, 0, 0]);
  });
});
