/**
 * The one stream of Core's, opened and kept open with the channels that are wanted (apps/core/docs/channels.md).
 *
 * It stands once Core has said `ready` and has every channel that was wanted by then: those that its address had no
 * room for are added by a call. Core says something every few seconds, and names how often. A stream that was silent
 * for SILENT_BEATS of those has died without a word: another is opened at once. One that breaks is opened again after a
 * wait that grows to 5 s, for as long as it takes. A refusal ends it until somebody opens it again, once the sign-in is
 * good.
 *
 * Each has an id of its own, so that a call which was made for the one before changes nothing of the next.
 */

import type { ChannelEvent } from 'pilot-core-frame';
import { retryDelay } from 'pilot-core-frame/retry-delay';
import type { components, paths } from '@/lib/api/generated/types';
import { addressOf, StreamChannels, type ChannelsChange } from '@/lib/stream/channels';
import { makeUniqueToken } from '@/lib/utils/random';

/** A stream counts as gone once it was silent for so many of its heartbeats. */
const SILENT_BEATS = 2;

/** How long Core has to change the channels, in milliseconds. */
const ANSWER_MS = 10_000;

const CHANGE = '/api/core/ui/sse/channels' satisfies keyof paths;

type Change = components['schemas']['ChannelsChangeSchema.02da186'];

/** An event as Core sends it. One that came by no channel, as a task's, has none. */
interface Envelope {
  type: string;
  payload: unknown;
  channel?: string;
}

/** Who holds the stream hears so of it. */
export interface StreamWatcher {
  /** It stands, broke, was tried in vain or has other channels. */
  changed: () => void;
  heard: (event: ChannelEvent) => void;
  /** Core lets nobody have it who isn't signed in, or no longer whoever was. */
  refused: () => void;
}

/** A stream that is open, or is being opened. */
interface Open {
  source: EventSource;
  id: string;
  channels: StreamChannels;
  ready: boolean;
  /** Whether a call that changes its channels is under way, one at a time. */
  changing: boolean;
  heardAt: number;
}

/** Asks Core for the change. The status of its answer; none where there is no answer. */
async function ask(change: Change): Promise<number | null> {
  try {
    const { status } = await fetch(CHANGE, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(change),
      signal: AbortSignal.timeout(ANSWER_MS),
    });
    return status;
  } catch {
    return null;
  }
}

const pause = (milliseconds: number) => new Promise<void>((resolve) => setTimeout(resolve, milliseconds));

export class CoreStream {
  stands = false;
  /** Whether an attempt to open it has failed since it last stood. */
  retrying = false;
  private wanted: ReadonlySet<string> = new Set();
  private current: Open | null = null;
  private attempts = 0;
  private again: ReturnType<typeof setTimeout> | undefined;
  private silence: ReturnType<typeof setTimeout> | undefined;
  private readonly watcher: StreamWatcher;

  constructor(watcher: StreamWatcher) {
    this.watcher = watcher;
  }

  /** Whether it is neither open nor about to be. */
  get idle(): boolean {
    return this.current === null && this.again === undefined;
  }

  /** Whether Core has all of these for it. */
  has(channels: Iterable<string>): boolean {
    return this.current?.channels.hasAll(channels) ?? false;
  }

  want(channels: ReadonlySet<string>): void {
    this.wanted = channels;
    if (this.current?.ready) void this.bringChannels(this.current);
  }

  /** Opens it at once, the waits begun again, unless it stands. */
  open(): void {
    if (this.stands) return;
    this.attempts = 0;
    this.attempt();
  }

  close(): void {
    this.end();
    this.retrying = false;
  }

  private attempt(): void {
    this.end();
    const id = makeUniqueToken(32);
    const { address, named } = addressOf(id, this.wanted);
    const source = new EventSource(address);
    const open: Open = { source, id, channels: new StreamChannels(named), ready: false, changing: false, heardAt: 0 };
    this.current = open;

    const heard = () => {
      open.heardAt = performance.now();
    };
    source.addEventListener('ready', ({ data }: MessageEvent<string>) => {
      heard();
      open.ready = true;
      this.watchSilence(open, SILENT_BEATS * 1000 * (JSON.parse(data) as { heartbeat: number }).heartbeat);
      void this.bringChannels(open);
    });
    source.addEventListener('heartbeat', heard);
    source.onmessage = ({ data }: MessageEvent<string>) => {
      heard();
      const { type, payload, channel } = JSON.parse(data) as Envelope;
      if (channel !== undefined) this.watcher.heard({ channel, name: type, data: payload });
    };
    source.addEventListener('rejected', () => this.refused());
    // Ended here, so that the browser opens none by itself.
    source.onerror = () => this.broke();
  }

  private end(): void {
    clearTimeout(this.again);
    clearTimeout(this.silence);
    this.again = undefined;
    this.current?.source.close();
    this.current = null;
    this.stands = false;
  }

  private broke(): void {
    this.retrying ||= !this.stands;
    this.end();
    this.attempts += 1;
    this.again = setTimeout(() => this.attempt(), retryDelay(this.attempts));
    this.watcher.changed();
  }

  private refused(): void {
    this.end();
    this.watcher.refused();
  }

  private watchSilence(open: Open, longest: number): void {
    const left = open.heardAt + longest - performance.now();
    if (left > 0) {
      this.silence = setTimeout(() => this.watchSilence(open, longest), left);
      return;
    }
    this.end();
    this.watcher.changed();
    this.attempt();
  }

  /** Asks Core for what the stream lacks until it has every channel that is wanted, and none besides. */
  private async bringChannels(open: Open): Promise<void> {
    if (open.changing) return;
    open.changing = true;
    let attempts = 0;
    for (let change = open.channels.changeTo(this.wanted); change !== null; change = open.channels.changeTo(this.wanted)) {
      const done = await this.make(open, change);
      // Another stream has taken its place.
      if (this.current !== open) return;
      if (done) {
        attempts = 0;
        if (this.stands) this.watcher.changed();
      } else {
        attempts += 1;
        await pause(retryDelay(attempts));
        if (this.current !== open) return;
      }
    }
    open.changing = false;
    if (!this.stands) {
      this.stands = true;
      this.retrying = false;
      this.attempts = 0;
    }
    this.watcher.changed();
  }

  /** Whether Core made the change. Where it has no such stream any more, or refuses it, the stream has ended here too. */
  private async make(open: Open, change: ChannelsChange): Promise<boolean> {
    const status = await ask({ request_id: open.id, ...change });
    if (this.current !== open) return false;
    if (status === 204) open.channels.made(change);
    else if (status === 409) this.broke();
    else if (status === 401 || status === 403) this.refused();
    return status === 204;
  }
}
