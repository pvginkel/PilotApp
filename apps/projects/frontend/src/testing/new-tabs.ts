/** The links a test presses that open a new tab, which none does here: it would take the page's place under the tests that run. */

import { onTestFinished } from 'vitest';

/**
 * The address of each link pressed from here to the test's end, as the app leaves the press to it: a
 * press the app stops, or takes for its own, is none of them.
 */
export function newTabs(): string[] {
  const opened: string[] = [];
  const keep = (event: MouseEvent) => {
    const link = (event.target as Element).closest('a[target="_blank"]');
    if (link === null || event.defaultPrevented) return;
    opened.push((link as HTMLAnchorElement).href);
    event.preventDefault();
  };
  // On the window, which hears of a press after everything the app draws.
  window.addEventListener('click', keep);
  onTestFinished(() => window.removeEventListener('click', keep));
  return opened;
}
