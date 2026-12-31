/**
 * Where the focus is while nothing of the page's own is open (use-focus-place.ts; D475), over frames whose pages are
 * plain ones. With the real apps in them it is tests/shell/keys.spec.ts's.
 */

import { useRef, useState } from 'react';
import { Menu } from 'pilot-ui';
import { describe, expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { KeysList } from '@/components/shell/keys-list';
import { useFocusPlace } from '@/hooks/use-focus-place';
import { AppPage, insideOf } from '@/testing/app-page';

/** A bar with a button, a menu and the list of keys, over an app's frame, one that opens, or the page's own screen. */
function Page({ frame = 'shown' }: { frame?: 'shown' | 'opening' | 'away' }) {
  const own = frame !== 'shown';
  const screen = useRef<HTMLElement>(null);
  useFocusPlace(screen, own ? 'own' : 'harbour');
  const [keys, setKeys] = useState(false);
  return (
    <>
      <div style={{ display: 'flex', gap: 16, height: 60 }}>
        <span>Pilot</span>
        <button type="button">Harbour</button>
        <button type="button" onClick={() => setKeys(true)}>
          Keys
        </button>
        <Menu
          label="Profile"
          testId="menu"
          trigger={({ toggle }) => (
            <button type="button" onClick={toggle}>
              AE
            </button>
          )}
        >
          <button type="button" role="menuitem">
            Sign out
          </button>
        </Menu>
      </div>
      <main ref={screen} className="screen" style={{ height: 400 }} tabIndex={-1}>
        <AppPage className={`app-frame ${frame}`} />
        {own && <input aria-label="Handle" />}
      </main>
      {keys && <KeysList onClose={() => setKeys(false)} />}
    </>
  );
}

const button = (name: string) => page.getByRole('button', { name, exact: true });

const focused = () => {
  const { activeElement: has } = document;
  return has?.getAttribute('title') ?? has?.getAttribute('aria-label') ?? (has?.childElementCount ? has.tagName : has?.textContent);
};
/** Once this answers, the focus is given where it was to be given: a timer runs behind those set before it. */
const givenBy = () => new Promise((done) => setTimeout(done));
const isAt = (where: string) => expect.poll(focused).toBe(where);

describe('With an app’s frame', () => {
  test('it is there from the start, and again as a press on the page’s own parts is over', async () => {
    await render(<Page />);
    await isAt('Harbour');
    // On a button, and on the bar itself, where nothing takes it.
    for (const press of [() => button('Harbour').click(), () => page.getByText('Pilot', { exact: true }).click()]) {
      let left = false;
      const frame = page.getByTitle('Harbour').element();
      frame.addEventListener('blur', () => (left = true), { once: true });
      await press();
      await expect.poll(() => left).toBe(true);
      await expect.poll(() => document.activeElement).toBe(frame);
    }
  });

  test('it is back as the menu closes, however that does, and as the list of keys does, whatever had it before', async () => {
    await render(<Page />);
    await isAt('Harbour');
    const frame = page.getByTitle('Harbour').element();
    const back = () => expect.poll(() => document.activeElement).toBe(frame);
    const menu = page.getByTestId('menu');
    for (const close of [() => userEvent.keyboard('{Escape}'), () => button('Harbour').click(), () => button('AE').click()]) {
      await button('AE').click();
      await isAt('Sign out');
      await close();
      await expect.element(menu).not.toBeInTheDocument();
      await back();
    }

    const list = page.getByTestId('shell.keys');
    (button('Keys').element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    await expect.element(list).toBeVisible();
    await userEvent.keyboard('{Escape}');
    await expect.element(list).not.toBeInTheDocument();
    await back();
  });

  test('a field that has it as its page comes in sight keeps it', async () => {
    const { rerender } = await render(<Page frame="opening" />);
    const { field } = await insideOf(page.getByTitle('Harbour'));
    await isAt('MAIN');
    field.focus();
    await rerender(<Page />);
    await givenBy();
    await userEvent.keyboard('Rain');
    expect(field.value).toBe('Rain');
  });

  test('whoever comes to the bar by the keyboard stays there', async () => {
    await render(<Page />);
    await isAt('Harbour');
    (button('Harbour').element() as HTMLElement).focus();
    await userEvent.keyboard('{Tab}{Shift>}{Tab}{/Shift}{Enter}');
    await givenBy();
    expect(document.activeElement).toBe(button('Harbour').element());
  });
});

describe('With the page’s own screen', () => {
  test('that has it, and a hidden frame no more', async () => {
    const { rerender } = await render(<Page />);
    const { element, field } = await insideOf(page.getByTitle('Harbour'));
    field.focus();
    expect(document.activeElement).toBe(element);
    await rerender(<Page frame="away" />);
    await isAt('MAIN');
    await userEvent.keyboard('Rain');
    expect(field.value).toBe('');
    // The keyboard's ring would be around the whole screen.
    expect(getComputedStyle(document.activeElement!).outlineStyle).toBe('none');
  });

  test('what has it there keeps it: a field, and the button of a menu that closes', async () => {
    await render(<Page frame="away" />);
    await isAt('MAIN');
    await page.getByLabelText('Handle').click();
    await userEvent.keyboard('ada');
    await expect.element(page.getByLabelText('Handle')).toHaveValue('ada');
    await button('AE').click();
    await isAt('Sign out');
    await userEvent.keyboard('{Escape}');
    await expect.element(page.getByTestId('menu')).not.toBeInTheDocument();
    await givenBy();
    expect(focused()).toBe('AE');
  });
});
