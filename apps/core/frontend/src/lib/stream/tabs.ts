/**
 * The tabs of a browser on the one stream of Core's: it has the channels that they want together, each tab gets the
 * events of its own, and a channel goes with the last tab that wants it. The stream is there for as long as a tab is.
 *
 * It runs in the worker that the tabs share, and in the page itself where there is none, for that one tab
 * (src/lib/event-stream.ts).
 */

import type { ChannelEvent } from 'pilot-core-frame';
import type { CoreStream, StreamWatcher } from '@/lib/stream/core-stream';

/** What a tab says. */
export type FromTab =
  /** All the channels that it wants from here on. `asked` numbers what it says so, one more each time. */
  | { type: 'want'; asked: number; channels: string[] }
  /** The stream is worth another attempt at once, as the browser is back online or the sign-in is good again. */
  | { type: 'open' };

/** What a tab is told. */
export type ToTab =
  /** The stream stands, with all the channels that the tab wanted by the number `asked`. */
  | { type: 'stands'; asked: number }
  /** It doesn't stand, and whether an attempt to open it has failed since it did. */
  | { type: 'down'; retrying: boolean }
  /** Core refused it. It is opened again once a tab says so. */
  | { type: 'refused' }
  | { type: 'event'; event: ChannelEvent };

type Tell = (said: ToTab) => void;

interface Tab {
  tell: Tell;
  channels: ReadonlySet<string>;
  /**
   * The number of its last word on them, 0 before the first, and that of the last that it was told it has, 0 where the
   * stream is gone since.
   */
  asked: number;
  told: number;
}

export class Tabs {
  private readonly tabs = new Set<Tab>();
  private readonly stream: Pick<CoreStream, 'stands' | 'retrying' | 'idle' | 'has' | 'want' | 'open' | 'close'>;

  constructor(streamFor: (watcher: StreamWatcher) => Tabs['stream']) {
    this.stream = streamFor({
      changed: () => this.tabs.forEach((tab) => this.tellHowItStands(tab)),
      heard: (event) => {
        for (const { tell, channels } of this.tabs) if (channels.has(event.channel)) tell({ type: 'event', event });
      },
      refused: () =>
        this.tabs.forEach((tab) => {
          tab.told = 0;
          tab.tell({ type: 'refused' });
        }),
    });
  }

  /** A tab is there, which `tell` tells, until it leaves. */
  join(tell: Tell): { hear: (said: FromTab) => void; leave: () => void } {
    const tab: Tab = { tell, channels: new Set(), asked: 0, told: 0 };
    this.tabs.add(tab);
    return {
      hear: (said) => {
        if (said.type === 'open') {
          this.stream.open();
          return;
        }
        tab.asked = said.asked;
        tab.channels = new Set(said.channels);
        this.wantTogether();
        // The first tab's, or one that came after Core refused the others.
        if (this.stream.idle) this.stream.open();
        this.tellHowItStands(tab);
      },
      leave: () => {
        this.tabs.delete(tab);
        this.wantTogether();
        if (this.tabs.size === 0) this.stream.close();
      },
    };
  }

  private wantTogether(): void {
    this.stream.want(new Set([...this.tabs].flatMap(({ channels }) => [...channels])));
  }

  private tellHowItStands(tab: Tab): void {
    const { stream } = this;
    if (!stream.stands) {
      tab.told = 0;
      tab.tell({ type: 'down', retrying: stream.retrying });
    } else if (tab.told !== tab.asked && stream.has(tab.channels)) {
      tab.told = tab.asked;
      tab.tell({ type: 'stands', asked: tab.asked });
    }
  }
}
