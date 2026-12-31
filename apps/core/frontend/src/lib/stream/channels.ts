/**
 * The channels of one stream of Core's: those that its address names, and how it gets the ones that are wanted
 * (apps/core/docs/channels.md, "A page's stream").
 */

import type { paths } from '@/lib/api/generated/types';

const STREAM = '/api/core/ui/sse/stream' satisfies keyof paths;

/** How long a stream's address may be: the page server takes a request's line up to 8 kB. */
const ADDRESS_MAX = 7500;

/** The address of a stream with the id `id`, and the channels that it names, as many of `channels` as there is room for. */
export function addressOf(id: string, channels: Iterable<string>): { address: string; named: string[] } {
  let address = `${STREAM}?${new URLSearchParams({ request_id: id })}`;
  const named: string[] = [];
  for (const channel of channels) {
    const longer = `${address}&${new URLSearchParams({ channel })}`;
    if (longer.length > ADDRESS_MAX) break;
    address = longer;
    named.push(channel);
  }
  return { address, named };
}

/** What a stream is to get, and to have no longer. */
export interface ChannelsChange {
  add: string[];
  drop: string[];
}

export class StreamChannels {
  /** Each that Core may have for the stream, and whether it surely has. */
  private readonly had: Map<string, boolean>;

  constructor(named: string[]) {
    this.had = new Map(named.map((channel) => [channel, true]));
  }

  hasAll(channels: Iterable<string>): boolean {
    return [...channels].every((channel) => this.had.get(channel) === true);
  }

  /**
   * What Core is to be asked for, so that the stream has what is `wanted` and nothing else; none where it is so. Until
   * the change is `made`, Core surely has none that is in it: the answer can be lost, and what is dropped can be
   * wanted again meanwhile.
   */
  changeTo(wanted: ReadonlySet<string>): ChannelsChange | null {
    const add = [...wanted].filter((channel) => this.had.get(channel) !== true);
    const drop = [...this.had.keys()].filter((channel) => !wanted.has(channel));
    if (add.length === 0 && drop.length === 0) return null;
    for (const channel of [...add, ...drop]) this.had.set(channel, false);
    return { add, drop };
  }

  /** Core has answered that it made the change. */
  made({ add, drop }: ChannelsChange): void {
    for (const channel of add) this.had.set(channel, true);
    for (const channel of drop) this.had.delete(channel);
  }
}
