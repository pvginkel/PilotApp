/**
 * The worker that all of a browser's tabs share, which holds the one stream of Core's for them (src/lib/stream/tabs.ts).
 * A browser says to nobody that a tab is gone, so each holds a lock of its own for as long as it is there, which the
 * worker gets once it isn't, however it went.
 */

import { CoreStream } from '@/lib/stream/core-stream';
import { Tabs, type FromTab } from '@/lib/stream/tabs';

/** The first word of a tab, which holds the lock of this name. */
export type Here = { type: 'here'; lock: string };

const tabs = new Tabs((watcher) => new CoreStream(watcher));

self.addEventListener('connect', (event) => {
  const [port] = (event as MessageEvent).ports;
  let tab: ReturnType<Tabs['join']>;
  port.onmessage = ({ data }: MessageEvent<Here | FromTab>) => {
    if (data.type === 'here') {
      tab = tabs.join((said) => port.postMessage(said));
      void navigator.locks.request(data.lock, tab.leave);
    } else tab.hear(data);
  };
});
