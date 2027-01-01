/**
 * The page's end of the stream of Core's events (tabs.ts has the other): who in the page listens to which channel, and
 * how the stream stands. Whoever listens hears once Core has the channel, and reads its data then. As the stream breaks
 * nothing is kept for later, so that everybody reads again once it is back.
 */

import { channelsBy, told, type Channels, type Told } from 'pilot-core-frame';
import { retryDelay } from 'pilot-core-frame/retry-delay';
import type { FromTab, ToTab } from '@/lib/stream/tabs';

/** How the stream stands: with every channel that the page wants, or it is being opened, or was tried in vain since it stood. */
export type StreamState = 'stands' | 'connecting' | 'retrying';

/** Who is signed in, once a renewal that was needed is through: somebody, nobody any more, or nobody can say yet. */
export type SignedIn = 'somebody' | 'nobody' | 'unknown';

/** The page's way to the stream, for as long as it hasn't left. */
export interface Link {
  say: (said: FromTab) => void;
  leave: () => void;
}

export class PageStream {
  /** Listens to a channel from here on. */
  readonly listen: Channels['listen'];
  readonly state: Told<StreamState>;
  private readonly tellState: (state: StreamState) => void;
  private readonly hearEvent: Channels['hear'];
  private readonly reach: (tell: (said: ToTab) => void) => Link;
  private readonly readSignedIn: () => Promise<SignedIn>;
  private link: Link | null = null;
  private readonly wanted = new Set<string>();
  /** The number of the last word on the channels, and whether it is yet to go out. */
  private asked = 0;
  private toSay = false;
  private waiting: { asked: number; ready: () => void }[] = [];
  /** How often Core has refused the stream since it last stood. */
  private refusals = 0;
  private again: ReturnType<typeof setTimeout> | undefined;

  constructor(reach: PageStream['reach'], readSignedIn: PageStream['readSignedIn']) {
    this.reach = reach;
    this.readSignedIn = readSignedIn;
    const { tell, ...state } = told<StreamState>('connecting');
    this.state = state;
    this.tellState = tell;
    const { listen, hear } = channelsBy(
      (channel) => this.add(channel),
      (channel) => this.drop(channel),
    );
    this.listen = listen;
    this.hearEvent = hear;
  }

  /** Opens the page's way to the stream; returns its end. */
  open(): () => void {
    const link = this.reach((said) => {
      if (this.link === link) this.hear(said);
    });
    this.link = link;
    this.sayWanted();
    const online = () => link.say({ type: 'open' });
    window.addEventListener('online', online);
    return () => {
      window.removeEventListener('online', online);
      clearTimeout(this.again);
      this.link = null;
      link.leave();
      this.tellState('connecting');
    };
  }

  private add(channel: string): Promise<void> {
    this.wanted.add(channel);
    this.sayWanted();
    return new Promise((ready) => this.waiting.push({ asked: this.asked, ready }));
  }

  private drop(channel: string): void {
    this.wanted.delete(channel);
    this.sayWanted();
  }

  /** Says which channels the page wants, once for all that changed in one go. */
  private sayWanted(): void {
    if (this.toSay) return;
    this.toSay = true;
    this.asked += 1;
    queueMicrotask(() => {
      this.toSay = false;
      this.link?.say({ type: 'want', asked: this.asked, channels: [...this.wanted] });
    });
  }

  private hear(said: ToTab): void {
    switch (said.type) {
      case 'event':
        this.hearEvent(said.event);
        break;
      case 'stands': {
        this.refusals = 0;
        this.tellState('stands');
        const ready = this.waiting.filter(({ asked }) => asked <= said.asked);
        this.waiting = this.waiting.filter(({ asked }) => asked > said.asked);
        for (const each of ready) each.ready();
        break;
      }
      case 'down':
        this.tellState(said.retrying ? 'retrying' : 'connecting');
        break;
      case 'refused':
        void this.recover();
        break;
    }
  }

  /**
   * Core refused the stream. Whoever is signed in gets it at once, after a wait where Core has refused them too, and
   * while nobody can say it is tried again after a wait. Nobody is on their way to the sign-in page already. Where the
   * stream stands again by then, as another tab had it opened, there is nothing left to do.
   */
  private async recover(): Promise<void> {
    const { link } = this;
    if (this.state.read() === 'stands') this.tellState('connecting');
    this.refusals += 1;
    const signedIn = await this.readSignedIn();
    if (this.link !== link || signedIn === 'nobody' || this.state.read() === 'stands') return;
    if (signedIn === 'unknown') this.tellState('retrying');
    const refused = signedIn === 'unknown' ? this.refusals : this.refusals - 1;
    clearTimeout(this.again);
    if (refused === 0) link!.say({ type: 'open' });
    else this.again = setTimeout(() => link!.say({ type: 'open' }), retryDelay(refused));
  }
}
