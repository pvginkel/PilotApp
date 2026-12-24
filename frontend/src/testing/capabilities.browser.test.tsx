/** What a browser test can lean on, shown on the app's own pieces: the pointer, the keyboard's focus, the clock, the clipboard, a write on its way, the window, cut text and motion; and what fails one. */

import { describe, expect, onTestFinished, test } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import { BusyIcon } from '@/components/shared/busy-icon';
import { CopyButton } from '@/components/shared/copy-button';
import { LinkedText } from '@/components/shared/linked-text';
import { ItemHead } from '@/components/timeline/item-head';
import { usePhone } from '@/hooks/use-phone';
import { usePress } from '@/hooks/use-press';
import { linker } from '@/lib/links';
import { copies } from '@/testing/clipboard';
import { advance, stopClock } from '@/testing/clock';
import { held } from '@/testing/held';
import { mount, newToasts } from '@/testing/mount';
import { item } from '@/testing/timeline';

const REPOS = linker({ ticket_id_pattern: '[A-Z]+-\\d+', ticket_url_template: null, environment_link_base_url: null, environments: [] });

describe('The pointer', () => {
  test('a link underlines under the mouse and has the colour of the text around it', async () => {
    const screen = await mount(<p data-testid="around"><LinkedText text="Port pvginkel/Example" /></p>, { link: REPOS });
    const link = screen.getByRole('link', { name: 'pvginkel/Example' });
    await expect.element(link).toHaveStyle({ textDecorationLine: 'none' });
    expect(getComputedStyle(link.element()).color).toBe(getComputedStyle(screen.getByTestId('around').element()).color);
    await link.hover();
    await expect.element(link).toHaveStyle({ textDecorationLine: 'underline' });
    await userEvent.unhover(link);
    await expect.element(link).toHaveStyle({ textDecorationLine: 'none' });
  });

  test('an item’s link icon and Discuss take room under the mouse alone', async () => {
    const screen = await mount(
      <article className="item open" data-testid="box">
        <ItemHead item={item()} />
      </article>,
    );
    const width = () => screen.getByTestId('timeline.item.discuss').element().getBoundingClientRect().width;
    await expect.poll(width).toBe(0);
    await screen.getByTestId('box').hover();
    await expect.poll(width).toBeGreaterThan(20);
  });
});

test('the keyboard’s focus shows as focus-visible, a press of the mouse’s not', async () => {
  const screen = await mount(<button type="button" className="btn">Send</button>);
  const button = screen.getByRole('button', { name: 'Send' });
  await userEvent.tab();
  await expect.element(button).toHaveFocus();
  expect(button.element().matches(':focus-visible')).toBe(true);
  (document.activeElement as HTMLElement).blur();
  await button.click();
  await expect.element(button).toHaveFocus();
  expect(button.element().matches(':focus-visible')).toBe(false);
});

test('the clock stands still until the test moves it, whatever waits meanwhile: a press’s spinner shows at 333 ms, not before', async () => {
  stopClock('2026-10-20T09:00:00Z');
  const screen = await mount(<BusyIcon busy>idle</BusyIcon>);
  const spinner = screen.css('.spinner');
  await advance(332);
  // An act that waits for the browser, and an assertion that looks again until it gives up.
  await screen.getByText('idle').hover();
  await expect(expect.element(spinner, { timeout: 300 }).toBeInTheDocument()).rejects.toThrow();
  expect(new Date().toISOString()).toBe('2026-10-20T09:00:00.332Z');
  expect(spinner.query()).toBeNull();
  await advance(1);
  expect(spinner.query()).not.toBeNull();
});

test('a copy goes to the clipboard, and its toast says so', async () => {
  const copied = copies();
  const toasts = newToasts();
  const screen = await mount(<CopyButton content="Plug it in." title="Copy" noun="action’s text" testId="copy" />, { toasts });
  await screen.getByTestId('copy').click();
  await expect.element(screen.getByTestId('copy')).toHaveAttribute('data-copy-state', 'success');
  expect(await copied.text()).toBe('Plug it in.');
  expect(toasts.showSuccess.mock.calls).toEqual([['Action’s text copied']]);
});

test('a write is a promise the test settles: until then its button waits', async () => {
  const write = held();
  function Save() {
    const press = usePress();
    return (
      <button type="button" className="btn" disabled={press.held !== null} onClick={() => press.run(() => write.promise)}>
        Save
      </button>
    );
  }
  const save = (await mount(<Save />)).getByRole('button', { name: 'Save' });
  await save.click();
  await expect.element(save).toBeDisabled();
  write.resolve();
  await expect.element(save).toBeEnabled();
});

test('a window that crosses a phone’s width draws again', async () => {
  function Which() {
    return <p>{usePhone() ? 'phone' : 'desk'}</p>;
  }
  const screen = await mount(<Which />);
  await expect.element(screen.getByText('desk')).toBeVisible();
  await page.viewport(390, 844);
  await expect.element(screen.getByText('phone')).toBeVisible();
  expect(document.documentElement.style.getPropertyValue('--zoom')).toBe(String(32 / 30));
});

test('a long title is cut, the whole of it its tooltip', async () => {
  const title = 'Which of the many tents '.repeat(20).trim();
  const screen = await mount(<article className="item open"><div className="item-title" title={title}>{title}</div></article>);
  const cut = screen.getByTitle(title).element();
  expect(cut.scrollWidth).toBeGreaterThan(cut.clientWidth);
  const { overflow, textOverflow } = getComputedStyle(cut);
  expect({ overflow, textOverflow }).toEqual({ overflow: 'hidden', textOverflow: 'ellipsis' });
});

test('a fade is instant where motion is reduced, and runs where it is not', async () => {
  const screen = await mount(<div className="animate-fade-in">New</div>);
  const fade = screen.getByText('New');
  await expect.element(fade).toHaveStyle({ animationDuration: '0s' });
  await commands.emulateMedia({ reducedMotion: 'no-preference' });
  await expect.element(fade).toHaveStyle({ animationDuration: '0.2s' });
});

/** Has a test pass where the setup (setup.browser.ts) failed it, on `words` alone, once its body had passed. */
function failedOn(words: string) {
  onTestFinished(({ task }) => {
    const result = task.result!;
    expect(result.errors?.map(({ message }) => message)).toEqual([words]);
    // Vitest's own `test.fails` takes any failure, and counts apart from the tests that passed.
    Object.assign(result, { state: 'pass', errors: undefined });
  });
}

describe('A test is failed by', () => {
  test('a request to the API', async () => {
    failedOn('A unit test has no backend, and this one asked it: /api/projects');
    await fetch('/api/projects');
  });

  test('a stream of the API’s', () => {
    failedOn('A unit test has no backend, and this one asked it: /api/sse/stream');
    new EventSource('/api/sse/stream').close();
  });

  test('an image of the API’s', async () => {
    failedOn('A unit test has no backend, and this one asked it: /api/attachments/1');
    const screen = await mount(<img src="/api/attachments/1" alt="A tent" />);
    await expect.poll(() => (screen.getByAltText('A tent').element() as HTMLImageElement).complete).toBe(true);
  });

  test('words on console.error', () => {
    failedOn('console.error: The dome has no pegs');
    console.error('%s has no pegs', 'The dome');
  });

  test('an error no one catches', () => {
    failedOn('No one catches this');
    setTimeout(() => {
      throw new Error('No one catches this');
    });
  });

  test('a refusal no one catches', () => {
    failedOn('No one catches this');
    void Promise.reject(new Error('No one catches this'));
  });
});
