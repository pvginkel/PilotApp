/**
 * Whether a phone's keyboard is up (keyboard.ts), by the window's height and the text fields of this page and of the app
 * that shows, whose page is a plain one: the navigation's tab line at the foot gives way to it. That a real app hears of
 * it is tests/shell/keyboard.spec.ts's.
 */

import { useSyncExternalStore } from 'react';
import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { PhoneEntries } from '@/components/shell/entries';
import { hearTypingOn, keyboardUp, startKeyboard } from '@/lib/keyboard';
import { AppPage, insideOf } from '@/testing/app-page';

const PHONE = { width: 390, height: 844 };
/** What a keyboard takes off the window, and a drop that no keyboard makes, as the browser's own bar. */
const [KEYBOARD, SHORT] = [320, 100];

const dropBy = (by: number) => page.viewport(PHONE.width, PHONE.height - by);

startKeyboard();

function Phone({ frame }: { frame: string }) {
  const up = useSyncExternalStore(keyboardUp.onChange, keyboardUp.read);
  return (
    <>
      <input aria-label="Handle" />
      <AppPage className={frame} />
      <PhoneEntries entries={[]} current={undefined} dots={[]} onGo={() => undefined} keyboardUp={up} />
    </>
  );
}

/** A phone's page with an app's frame, whose page has connected, and the tab line; the window as tall as it gets. */
async function drawn(frame = 'app-frame') {
  await dropBy(0);
  const screen = await render(<Phone frame={frame} />);
  const inside = await insideOf(screen.getByTitle('Harbour'));
  hearTypingOn(inside.window);
  return { ...inside, screen, tabs: screen.getByRole('tablist'), own: screen.getByLabelText('Handle').element() as HTMLElement };
}

test('it is up while a field of this page or of the app’s has the focus and the window has dropped by its height, until the window grows back', async () => {
  const { field, own, tabs } = await drawn();
  const heard = vi.fn();
  const stop = keyboardUp.onChange(() => heard(keyboardUp.read()));
  for (const typedIn of [own, field]) {
    typedIn.focus();
    await expect.element(tabs).toBeVisible();
    await dropBy(KEYBOARD);
    await expect.element(tabs).not.toBeInTheDocument();
    // The focus is off the field, and the keyboard not gone yet: the page stands as it was.
    typedIn.blur();
    expect(keyboardUp.read()).toBe(true);
    await dropBy(0);
    await expect.element(tabs).toBeVisible();
  }
  stop();
  expect(heard.mock.calls).toEqual([[true], [false], [true], [false]]);
});

test('a shorter drop is none, nor one with no text field focused, and it is up once one takes the focus then', async () => {
  const { field, button } = await drawn();
  field.focus();
  await dropBy(SHORT);
  expect(keyboardUp.read()).toBe(false);
  await dropBy(0);
  button.focus();
  await dropBy(KEYBOARD);
  expect(keyboardUp.read()).toBe(false);
  // No window's drop tells of it: the frame's own page does.
  field.focus();
  expect(keyboardUp.read()).toBe(true);
});

test('an app that doesn’t show has no say, and what has the focus in a frame inside one that does counts as a text field', async () => {
  const { field, element, window: app, screen } = await drawn();
  await screen.rerender(<Phone frame="app-frame opening" />);
  field.focus();
  await dropBy(KEYBOARD);
  expect(keyboardUp.read()).toBe(false);

  await dropBy(0);
  await screen.rerender(<Phone frame="app-frame" />);
  app.document.body.insertAdjacentHTML('beforeend', '<iframe srcdoc="<textarea></textarea>"></iframe>');
  const inner = app.document.querySelector('iframe')!;
  await expect.poll(() => inner.contentDocument?.querySelector('textarea')).toBeTruthy();
  inner.contentDocument!.querySelector('textarea')!.focus();
  expect(document.activeElement).toBe(element);
  await dropBy(KEYBOARD);
  expect(keyboardUp.read()).toBe(true);
});

test('a page that comes into the frame with the focus in a field already is looked at at once', async () => {
  const { field, window: app, button } = await drawn();
  button.focus();
  await dropBy(KEYBOARD);
  app.addEventListener('focusin', (event) => event.stopImmediatePropagation(), { capture: true });
  field.focus();
  expect(keyboardUp.read()).toBe(false);
  hearTypingOn(app);
  expect(keyboardUp.read()).toBe(true);
});
