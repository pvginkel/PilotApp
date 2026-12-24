/**
 * The link icon (F187.3): a press copies the thing's full link, as plain text and, as HTML, under
 * the thing's name; the icon is the check in the success green for 1.5 s, and a toast says the link
 * was copied; a copy the browser refuses, its permission to the clipboard taken, is an error toast
 * and no check. Where the icon stands is tests/timeline/link-pair.spec.ts's.
 */

import { afterEach, describe, expect, onTestFinished, test, vi } from 'vitest';
import { commands, userEvent } from 'vitest/browser';
import { LinkButton } from '@/components/shared/link-button';
import { copies } from '@/testing/clipboard';
import { advance } from '@/testing/clock';
import { computedColour, coloursOf } from '@/testing/colours';
import { mount, newToasts } from '@/testing/mount';

const LINK = 'https://pilot.example.com/projects/camping/items/1-which-tent';

async function drawn(name = 'Which tent?') {
  const toasts = newToasts();
  const screen = await mount(<LinkButton link={LINK} name={name} testId="link" />, { toasts });
  return { toasts, button: screen.getByTestId('link') };
}

describe('A press on the link icon', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  for (const [name, words] of [
    ['Which tent?', 'Which tent?'],
    ['Pegs & <rope>', 'Pegs &amp; &lt;rope&gt;'],
  ] as const) {
    test(`copies the thing’s full link as plain text and, as HTML, under the thing’s name: ${name}`, async () => {
      const copied = copies();
      const { toasts, button } = await drawn(name);
      await expect.element(button).toHaveAttribute('title', 'Copy the link');
      await button.click();
      await expect.element(button).toHaveAttribute('data-copy-state', 'success');
      expect(await copied.text()).toBe(LINK);
      expect(await copied.html()).toBe(`<a href="${LINK}">${words}</a>`);
      expect(toasts.showSuccess.mock.calls).toEqual([['Link copied']]);
    });
  }

  test('its icon is the check in the success green for 1.5 s, then the link again', async () => {
    const copied = copies();
    const { button } = await drawn();
    // The browser copies for a page that has the focus, which the first press gives it. No look below
    // waits: one that looks again would move the clock.
    await userEvent.click(document.body);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const element = button.element() as HTMLElement;
    const shown = () => [element.dataset.copyState, element.querySelector('svg')!.classList.contains('lucide-check')];
    element.click();
    await copied.text();
    await advance(0);
    expect(shown()).toEqual(['success', true]);
    expect(coloursOf(element.querySelector('.lucide-check')!).text).toEqual(computedColour('hsl(var(--success))'));
    await advance(1_499);
    expect(shown()).toEqual(['success', true]);
    await advance(1);
    expect(shown()).toEqual(['idle', false]);
    expect(element.querySelector('svg')!.classList.contains('lucide-link')).toBe(true);
  });

  test('refused by the browser, the page given no permission to the clipboard, shows an error toast and no check', async () => {
    await commands.allowClipboard(false);
    onTestFinished(() => commands.allowClipboard(true));
    const { toasts, button } = await drawn();
    await button.click();
    await expect.poll(() => toasts.showError.mock.calls).toEqual([['The browser refused to copy the link']]);
    expect(toasts.showSuccess).not.toHaveBeenCalled();
    await expect.element(button).toHaveAttribute('data-copy-state', 'idle');
    await expect.element(button.css('svg')).toHaveClass('lucide-link');
  });
});
