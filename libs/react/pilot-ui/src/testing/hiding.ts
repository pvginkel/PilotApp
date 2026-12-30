/**
 * The page of a browser test hidden whole and shown again, as a page's frame is with `display: none`: nothing
 * on it has a size, and all of it is scrolled to 0, until it is shown.
 */

import { onTestFinished } from 'vitest';

/** The next frame and the one after it: by then the events of the scrolls so far have come, and the observers have been told of the sizes. */
const twoFrames = () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));

/** Hides the page, until `showPage()` or the test's end, and answers once the page has been told of it. The event of a scroll made just before comes after the hiding. */
export async function hidePage(): Promise<void> {
  document.body.style.display = 'none';
  onTestFinished(() => void (document.body.style.display = ''));
  await twoFrames();
}

/** Shows the page again, and answers once the page has been told of it. What React draws of that may come a moment later. */
export async function showPage(): Promise<void> {
  document.body.style.display = '';
  await twoFrames();
}
