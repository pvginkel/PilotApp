/** Whether the page is in view, by the shell's word on its frame and the browser's on its tab (`page-in-view.ts`). */

import { told } from 'pilot-core-frame';
import { expect, onTestFinished, test, vi } from 'vitest';
import { inViewBy } from '@/lib/page-in-view';

/** A page in a frame that the shell shows or not, in a tab that the browser shows or not, and how often it was told of a change. */
function pageIn({ frame, tab }: { frame: boolean; tab: boolean }) {
  const { tell, ...shown } = told(frame);
  let state: DocumentVisibilityState = tab ? 'visible' : 'hidden';
  const browser = vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => state);
  onTestFinished(() => browser.mockRestore());
  const inView = inViewBy(shown);
  const changed = vi.fn();
  const stop = inView.onChange(changed);
  onTestFinished(stop);
  return {
    inView,
    changed,
    stop,
    showFrame: tell,
    showTab: (shows: boolean) => {
      state = shows ? 'visible' : 'hidden';
      document.dispatchEvent(new Event('visibilitychange'));
    },
  };
}

test.each([
  { frame: true, tab: true, inView: true },
  { frame: false, tab: true, inView: false },
  { frame: true, tab: false, inView: false },
  { frame: false, tab: false, inView: false },
])('A frame shown: $frame, in a tab shown: $tab, has a page in view: $inView', ({ frame, tab, inView }) => {
  expect(pageIn({ frame, tab }).inView.read()).toBe(inView);
});

test('It is told as either hides the page and as the last of them shows it again, and of nothing that changes neither', () => {
  const { inView, changed, stop, showFrame, showTab } = pageIn({ frame: true, tab: true });
  showFrame(false);
  expect(changed).toHaveBeenCalledTimes(1);
  expect(inView.read()).toBe(false);
  // The tab goes, and is back while the shell shows another screen.
  showTab(false);
  showTab(true);
  expect(changed).toHaveBeenCalledTimes(1);
  showFrame(true);
  expect(changed).toHaveBeenCalledTimes(2);
  expect(inView.read()).toBe(true);
  showTab(false);
  expect(changed).toHaveBeenCalledTimes(3);
  showTab(true);
  expect(changed).toHaveBeenCalledTimes(4);

  stop();
  showTab(false);
  showFrame(false);
  expect(changed).toHaveBeenCalledTimes(4);
});
