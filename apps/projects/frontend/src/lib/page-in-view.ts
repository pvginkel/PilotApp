/**
 * Whether the page is in view: the shell shows the frame that it is in, and the browser the tab. A frame that the shell
 * hides is `visible` to the browser still, so the browser's word alone isn't enough.
 */

import type { Told } from 'pilot-core-frame';
import { frame } from '@/lib/frame';

/** It in a frame of which the shell says whether it is `shown`; told at each change of the two together. */
export function inViewBy(shown: Told<boolean>): Told<boolean> {
  const read = () => shown.read() && document.visibilityState === 'visible';
  return {
    read,
    onChange: (listener) => {
      let last = read();
      const look = () => {
        if (read() === last) return;
        last = !last;
        listener();
      };
      const stop = shown.onChange(look);
      document.addEventListener('visibilitychange', look);
      return () => {
        stop();
        document.removeEventListener('visibilitychange', look);
      };
    },
  };
}

export const PAGE_IN_VIEW = inViewBy({
  read: () => frame().shown.read(),
  onChange: (listener) => frame().shown.onChange(listener),
});
