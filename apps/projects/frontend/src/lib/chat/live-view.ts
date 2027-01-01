/**
 * A view of records that grow: what is read of them and what is heard of them as they are written, so that none is missed and
 * none stands twice. It reads at once as it opens, and each time that something says there may be more than it has: a channel
 * that it begins to hear or hears again after a break, a record that is too large for an event and comes as its number alone,
 * and whatever its use asks for (`readOn`). A read asked for during one follows it.
 *
 * What it hears waits while such a read is owed, and is given after it: a record got both ways has the same run and `seq`,
 * which the client's reducer drops, and a partial that came before a record that a read gave of its run is stale, and is
 * dropped. So a read that began before a channel was heard never has what follows a gap.
 */

import { sessionOf } from '@/lib/channel-names';
import type { Follow, Hears } from '@/lib/following';
import type { StreamEventLine } from './claude-lines';
import type { ChatFrame, ChatRecord } from './records';

/** What the event `session` carries: a frame of the Session's that it names, a record over an event's limit by its number alone. */
type SessionEvent =
  | { session: string; frame: 'record'; data: ChatRecord }
  | { session: string; frame: 'partial'; data: StreamEventLine }
  | { session: string; frame: 'too_large'; data: { seq: number } }
  | { session: string; frame: 'end' };

/** The number of the last record that was read, by its run, a Session. */
export type LastRead = ReadonlyMap<string, number>;

interface LiveViewParts {
  follow: Follow;
  /** Gives each record after the last that was given, and answers the last number of each run; null where the view closed meanwhile. */
  read: () => Promise<LastRead | null>;
  /** A frame of a run's, as it is written. */
  give: (run: string, frame: ChatFrame) => void;
  /** Whether what is written is given as it is written from here on. */
  onLive: (live: boolean) => void;
  /** A read failed, which closes the view: the client opens another where this one ended. */
  onDrop: () => void;
}

export class LiveView {
  /** The channels it hears, each with whether Core has it now, and its end. */
  private readonly channels = new Map<string, { there: boolean; stop: () => void }>();
  /** What it heard since it is to read on; null while nothing is owed. */
  private waiting: SessionEvent[] | null = [];
  private readonly lastRead = new Map<string, number>();
  private reading = false;
  private owed = false;
  private closed = false;
  private readonly parts: LiveViewParts;

  constructor(parts: LiveViewParts) {
    this.parts = parts;
  }

  /** Whether it is closed, which a read under way asks between its pages. */
  readonly isClosed = (): boolean => this.closed;

  /** Hears a run's frames from here on. */
  hearRun(run: string): void {
    this.hear(sessionOf(run), { session: (event) => this.heard(event as SessionEvent) });
  }

  /** Hears a channel from here on, and reads on once it does. */
  hear(channel: string, hears: Hears): void {
    if (this.closed || this.channels.has(channel)) return;
    const own = { there: false, stop: () => {} };
    this.channels.set(channel, own);
    own.stop = this.parts.follow([channel], {
      hears,
      live: () => {
        own.there = true;
        this.readOn();
      },
      lost: () => {
        own.there = false;
        // The text that came so far goes on behind a gap.
        this.waiting = [];
        this.parts.onLive(false);
      },
    });
  }

  /** Reads what is after the last record, which there may be more of. */
  readOn(): void {
    if (this.closed) return;
    this.waiting ??= [];
    this.owed = true;
    if (!this.reading) void this.readAll();
  }

  close(): void {
    this.closed = true;
    for (const { stop } of this.channels.values()) stop();
  }

  private heard(event: SessionEvent): void {
    if (this.closed) return;
    if (this.waiting === null && event.frame !== 'too_large') {
      this.parts.give(event.session, frameOf(event));
      return;
    }
    (this.waiting ??= []).push(event);
    if (event.frame === 'too_large') this.readOn();
  }

  private async readAll(): Promise<void> {
    this.reading = true;
    try {
      while (this.owed) {
        this.owed = false;
        const read = await this.parts.read();
        if (read === null) return;
        for (const [run, seq] of read) this.lastRead.set(run, seq);
      }
    } catch {
      if (this.closed) return;
      this.close();
      this.parts.onDrop();
      return;
    } finally {
      this.reading = false;
    }
    // One that Core doesn't have yet, or lost, has it read on again once it does.
    if ([...this.channels.values()].some(({ there }) => !there)) return;
    const came = this.waiting ?? [];
    this.waiting = null;
    for (const event of this.freshOf(came)) this.parts.give(event.session, frameOf(event));
    this.parts.onLive(true);
  }

  /** What came during the reads, less each partial that came before a record that they gave of its run, and the numbers alone. */
  private freshOf(came: readonly SessionEvent[]): Exclude<SessionEvent, { frame: 'too_large' }>[] {
    const stale = new Map<string, number>();
    came.forEach((event, index) => {
      if ((event.frame === 'record' || event.frame === 'too_large') && event.data.seq <= (this.lastRead.get(event.session) ?? 0)) stale.set(event.session, index);
    });
    return came.filter((event, index) => event.frame !== 'too_large' && (event.frame !== 'partial' || index > (stale.get(event.session) ?? -1))) as Exclude<
      SessionEvent,
      { frame: 'too_large' }
    >[];
  }
}

function frameOf(event: Exclude<SessionEvent, { frame: 'too_large' }>): ChatFrame {
  switch (event.frame) {
    case 'record':
      return { type: 'record', record: event.data };
    case 'partial':
      return { type: 'partial', line: event.data };
    case 'end':
      return { type: 'end' };
  }
}
