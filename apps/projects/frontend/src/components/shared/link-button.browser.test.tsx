/**
 * The link icon (F187.3): a press copies the thing's full link, as plain text and, as HTML, under
 * the thing's name; the icon is the check in the success green for 1.5 s, and a toast says the link
 * was copied; a copy the browser refuses, its permission to the clipboard taken, is an error toast
 * and no check. Where the icon stands is link-pair.browser.test.tsx's, under timeline/.
 */

import { describe, expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { LinkButton } from '@/components/shared/link-button';
import { copies } from 'pilot-ui/testing/clipboard';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { computedColour, coloursOf } from 'pilot-ui/testing/colours';
import { mount, newToasts } from '@/testing/mount';

const LINK = 'https://pilot.example.com/projects/camping/items/1-which-tent';

async function drawn(name = 'Which tent?') {
  const toasts = newToasts();
  const screen = await mount(<LinkButton link={LINK} name={name} testId="link" />, { toasts });
  return { toasts, button: screen.getByTestId('link') };
}

describe('A press on the link icon', () => {
  for (const [name, words] of [
    ['Which tent?', 'Which tent?'],
    ['Pegs & <rope>', 'Pegs &amp; &lt;rope&gt;'],
  ] as const) {
    test(`copies the thing’s full link as plain text and, as HTML, under the thing’s name: ${name}`, async () => {
      // The check stands until the clock moves, as long as the test looks at it.
      stopClock();
      const copied = copies();
      const { toasts, button } = await drawn(name);
      await expect.element(button).toHaveAttribute('title', 'Copy the link');
      await button.click();
      await expect.element(button).toHaveAttribute('data-copy-state', 'success');
      expect(await copied.text()).toBe(LINK);
      expect(await copied.html()).toBe(`<a href="${LINK}">${words}</a>`);
      expect(toasts.showSuccess.mock.calls).toEqual([['Link copied', 'copy']]);
    });
  }

  test('its icon is the check in the success green for 1.5 s, then the link again', async () => {
    const { button } = await drawn();
    stopClock();
    const element = button.element() as HTMLElement;
    const shown = () => [element.dataset.copyState, element.querySelector('svg')!.classList.contains('lucide-check')];
    await button.click();
    await expect.poll(shown).toEqual(['success', true]);
    expect(coloursOf(element.querySelector('.lucide-check')!).text).toEqual(computedColour('hsl(var(--success))'));
    await advance(1_499);
    expect(shown()).toEqual(['success', true]);
    await advance(1);
    expect(shown()).toEqual(['idle', false]);
    expect(element.querySelector('svg')!.classList.contains('lucide-link')).toBe(true);
  });

  test('refused by the browser, the page given no permission to the clipboard, shows an error toast and no check', async () => {
    await commands.refuseClipboard();
    const { toasts, button } = await drawn();
    await button.click();
    await expect.poll(() => toasts.showError.mock.calls).toEqual([['The browser refused to copy the link', 'copy']]);
    expect(toasts.showSuccess).not.toHaveBeenCalled();
    await expect.element(button).toHaveAttribute('data-copy-state', 'idle');
    await expect.element(button.css('svg')).toHaveClass('lucide-link');
  });
});
