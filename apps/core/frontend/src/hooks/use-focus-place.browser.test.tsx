/**
 * Where the focus is while nothing of the page's own is open (use-focus-place.ts; D475), over frames whose pages are
 * plain ones. With the real apps in them it is tests/shell/keys.spec.ts's.
 */

import { useRef, useState } from 'react';
import { Menu, Popover, ToastComponent, ToastStack } from 'pilot-ui';
import { describe, expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { KeysList } from '@/components/shell/keys-list';
import { OFFERED } from '@/exceptions/device-notifications';
import { Offer } from '@/exceptions/notifications-offer';
import { useFocusPlace } from '@/hooks/use-focus-place';
import { useKeysListKey } from '@/lib/keys';
import { AppPage, insideOf } from '@/testing/app-page';

/**
 * The offer of the notifications and a bar with a button, the list of keys, a badge with a popover and a menu, over an
 * app's frame, one that opens, or the page's own screen.
 */
function Page({ frame = 'shown', fog = true, offer = false }: { frame?: 'shown' | 'opening' | 'away'; fog?: boolean; offer?: boolean }) {
  const own = frame !== 'shown';
  const screen = useRef<HTMLElement>(null);
  useFocusPlace(screen, own ? 'own' : 'harbour');
  const [keys, setKeys] = useState(false);
  useKeysListKey(() => setKeys(true));
  return (
    <>
      {offer && <Offer available on={false} blocked={false} onTurnOn={() => {}} />}
      <div style={{ display: 'flex', gap: 16, height: 60 }}>
        <span>Pilot</span>
        <button type="button">Harbour</button>
        <button type="button" onClick={() => setKeys(true)}>
          Keys
        </button>
        {fog && (
          <Popover
            label="Fog in the harbour"
            className="gold-pop"
            testId="pop"
            trigger={({ toggle }) => (
              <button type="button" onClick={toggle}>
                Fog
              </button>
            )}
          >
            {(close) => (
              <>
                <p>No ship sails.</p>
                <button type="button" onClick={close}>
                  Send the pilots out
                </button>
              </>
            )}
          </Popover>
        )}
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

/** The page with a toast for each of `words`, which goes as it is closed. */
function WithToasts({ words, ...around }: { words: string[]; frame?: 'away'; fog?: boolean }) {
  const [toasts, setToasts] = useState(words);
  return (
    <ToastStack>
      <Page {...around} />
      {toasts.map((message) => (
        <ToastComponent
          key={message}
          toast={{ id: message, type: 'info', message }}
          onRemove={(id) => setToasts((left) => left.filter((toast) => toast !== id))}
          exposeInternals={false}
        />
      ))}
    </ToastStack>
  );
}

const toasts = page.getByTestId('app-shell.toast.item');
const toastsList = page.getByTestId('app-shell.toast.viewport');
const button = (name: string) => page.getByRole('button', { name, exact: true });
const pop = page.getByTestId('pop');

const focused = () => {
  const { activeElement: has } = document;
  return has?.getAttribute('title') ?? has?.getAttribute('aria-label') ?? (has?.childElementCount ? has.tagName : has?.textContent);
};
/** Once this answers, the focus is given where it was to be given: a timer runs behind those set before it. */
const givenBy = () => new Promise((done) => setTimeout(done));
const isAt = (where: string) => expect.poll(focused).toBe(where);

/** Opens the badge's popover by the keyboard, whoever has the focus before, and goes on to the button in it. */
async function intoThePopoverByKeys() {
  (button('Keys').element() as HTMLElement).focus();
  await userEvent.keyboard('{Tab}');
  expect(focused()).toBe('Fog');
  await userEvent.keyboard('{Enter}');
  await expect.element(pop).toBeVisible();
  await userEvent.keyboard('{Tab}');
  expect(focused()).toBe('Send the pilots out');
}

/** Esc, once the popover is gone for it and the focus is where it goes then. */
async function closeThePopover() {
  await userEvent.keyboard('{Escape}');
  await expect.element(pop).not.toBeInTheDocument();
  await givenBy();
}

/** Presses `key` on a button of the offer, which goes at it. */
async function answerTheOffer(answer: string, key: string) {
  (button(answer).element() as HTMLElement).focus();
  await userEvent.keyboard(key);
  await expect.element(button(answer)).not.toBeInTheDocument();
}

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

  test('it is back as the menu, the popover or the list of keys closes that a press opened, however that does', async () => {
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

    await button('Fog').click();
    await expect.element(pop).toBeVisible();
    await userEvent.keyboard('{Tab}');
    expect(focused()).toBe('Send the pilots out');
    await closeThePopover();
    await back();

    const list = page.getByTestId('shell.keys');
    await button('Keys').click();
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

  test('and is back at what they opened the list of keys, a popover or a menu from as that closes', async () => {
    await render(<Page />);
    await isAt('Harbour');
    (button('Harbour').element() as HTMLElement).focus();
    await userEvent.keyboard('{Tab}{Enter}');
    const list = page.getByTestId('shell.keys');
    await expect.element(list).toBeVisible();
    await userEvent.keyboard('{Escape}');
    await expect.element(list).not.toBeInTheDocument();
    await givenBy();
    expect(focused()).toBe('Keys');

    // With the focus in the popover as it closes, and on the badge, where the popover leaves it.
    await intoThePopoverByKeys();
    await closeThePopover();
    expect(focused()).toBe('Fog');
    await userEvent.keyboard('{Enter}');
    await expect.element(pop).toBeVisible();
    await closeThePopover();
    expect(focused()).toBe('Fog');

    await userEvent.keyboard('{Tab}{Enter}');
    await isAt('Sign out');
    await userEvent.keyboard('{Escape}');
    await expect.element(page.getByTestId('menu')).not.toBeInTheDocument();
    await givenBy();
    expect(focused()).toBe('AE');
  });

  test('or stays at the part of the bar that they went on to meanwhile', async () => {
    await render(<Page />);
    await isAt('Harbour');
    await intoThePopoverByKeys();
    await userEvent.keyboard('{Tab}');
    await closeThePopover();
    expect(focused()).toBe('AE');
  });

  test('a press into what they opened has it go to the app again', async () => {
    await render(<Page />);
    await isAt('Harbour');
    await intoThePopoverByKeys();
    await page.getByText('No ship sails.').click();
    await expect.element(pop).toBeVisible();
    await closeThePopover();
    expect(document.activeElement).toBe(page.getByTitle('Harbour').element());
  });

  test('a badge that goes after its button was used gives it to the app', async () => {
    const { rerender } = await render(<Page />);
    await isAt('Harbour');
    await intoThePopoverByKeys();
    await userEvent.keyboard('{Enter}');
    await expect.element(pop).not.toBeInTheDocument();
    await givenBy();
    expect(focused()).toBe('Fog');
    await rerender(<Page fog={false} />);
    await expect.poll(() => document.activeElement).toBe(page.getByTitle('Harbour').element());
  });

  test('a badge that somebody came to by the keyboard, and that goes by itself, gives it to the app', async () => {
    const { rerender } = await render(<Page />);
    await isAt('Harbour');
    (button('Keys').element() as HTMLElement).focus();
    await userEvent.keyboard('{Tab}');
    expect(focused()).toBe('Fog');
    await rerender(<Page fog={false} />);
    await expect.poll(() => document.activeElement).toBe(page.getByTitle('Harbour').element());
  });

  test('a badge that had it all along as Esc closed its popover, and that goes by itself, gives it to the app', async () => {
    const { rerender } = await render(<Page />);
    await isAt('Harbour');
    (button('Keys').element() as HTMLElement).focus();
    await userEvent.keyboard('{Tab}{Enter}');
    await expect.element(pop).toBeVisible();
    expect(focused()).toBe('Fog');
    await closeThePopover();
    expect(focused()).toBe('Fog');
    await rerender(<Page fog={false} />);
    await expect.poll(() => document.activeElement).toBe(page.getByTitle('Harbour').element());
  });

  test('a badge that goes while a press on the bar is under way leaves it to the end of that', async () => {
    const { rerender } = await render(<Page />);
    await isAt('Harbour');
    // As the start of a press does where nothing takes it.
    page.getByTitle('Harbour').element().blur();
    await rerender(<Page fog={false} />);
    await givenBy();
    expect(document.activeElement).toBe(document.body);
  });

  test.each(['Turn on', 'Not now'])('the offer of the notifications gives it to the app as a key on %s answers it', async (answer) => {
    OFFERED.keep(false);
    await render(<Page offer />);
    await isAt('Harbour');
    for (const key of ['{Enter}', ' ']) {
      await answerTheOffer(answer, key);
      await expect.poll(() => document.activeElement).toBe(page.getByTitle('Harbour').element());
      OFFERED.keep(false);
      await expect.element(button(answer)).toBeVisible();
    }
  });

  test.each(['{Enter}', ' ', '{Escape}'])('the last toast gives it to the app as %s closes it, and one before it leaves it to the toasts', async (key) => {
    await render(<WithToasts words={['Rain at noon', 'Fog at night']} />);
    await isAt('Harbour');
    (toasts.first().getByRole('button', { name: 'Close' }).element() as HTMLElement).focus();
    await userEvent.keyboard(key);
    await expect.element(toasts).toMatchTextContent('Fog at night');
    await givenBy();
    expect(document.activeElement).toBe(toastsList.element());

    await userEvent.keyboard('{Tab}');
    expect(document.activeElement).toBe(toasts.element());
    await userEvent.keyboard(key === '{Escape}' ? key : `{Tab}${key}`);
    await expect.element(toasts).not.toBeInTheDocument();
    await expect.poll(() => document.activeElement).toBe(page.getByTitle('Harbour').element());
  });

  test.each(['its badge', 'the app, where the badge is gone,'])('%s has it as a popover closes that a key opened, and over which the last toast was closed', async (whose) => {
    const { rerender } = await render(<WithToasts words={['Rain at noon']} />);
    await isAt('Harbour');
    await intoThePopoverByKeys();
    (toasts.getByRole('button', { name: 'Close' }).element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    await expect.element(toasts).not.toBeInTheDocument();
    await expect.element(pop).toBeVisible();
    if (whose === 'its badge') {
      await closeThePopover();
      expect(focused()).toBe('Fog');
    } else {
      await rerender(<WithToasts words={[]} fog={false} />);
      await expect.poll(() => document.activeElement).toBe(page.getByTitle('Harbour').element());
    }
  });

  test('an app that comes in sight while the list of keys is open has it as that closes', async () => {
    const { rerender } = await render(<Page frame="opening" />);
    await isAt('MAIN');
    await userEvent.keyboard('?');
    const list = page.getByTestId('shell.keys');
    await expect.element(list).toBeVisible();
    await rerender(<Page />);
    await userEvent.keyboard('{Escape}');
    await expect.element(list).not.toBeInTheDocument();
    await expect.poll(() => document.activeElement).toBe(page.getByTitle('Harbour').element());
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

    await intoThePopoverByKeys();
    await closeThePopover();
    expect(focused()).toBe('Fog');
  });

  test('Tab goes on in the bar after the offer of the notifications was answered with a key', async () => {
    OFFERED.keep(false);
    await render(<Page frame="away" offer />);
    await isAt('MAIN');
    await answerTheOffer('Not now', '{Enter}');
    await givenBy();
    expect(document.activeElement).toBe(document.body);
    await userEvent.keyboard('{Tab}');
    expect(focused()).toBe('Harbour');
  });

  test('the toasts’ list keeps it as the last toast is closed with a key', async () => {
    await render(<WithToasts words={['Rain at noon']} frame="away" />);
    await isAt('MAIN');
    (toasts.getByRole('button', { name: 'Close' }).element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    await expect.element(toasts).not.toBeInTheDocument();
    await givenBy();
    expect(document.activeElement).toBe(toastsList.element());
  });
});
