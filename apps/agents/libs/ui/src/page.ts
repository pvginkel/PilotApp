/** What the page that mounts the library hands it, beside where its popover stands in Esc's order. */

import type { OverruleKind, Usage } from './usage';

/**
 * Agents' internal API, the calls of it that the ring makes, as the page's client has them. The pattern is that
 * of a component that calls its owner: it is Agents', so it calls Agents, from whichever app's page it is built
 * into, and never the API of that app. The page hands it the client, by a name that says whose API it calls, so
 * that nobody mounts it and finds out later that it talks to another backend.
 *
 * A call that is refused rejects with an error in the API's words, which the page tells: the library shows none.
 */
export interface AgentsClient {
  /** The week's usage. */
  usage: () => Promise<Usage>;
  /** Gives an overrule for the halt that `ahead_of` names, in the place of the one given. */
  giveOverrule: (overrule: { kind: OverruleKind; ahead_of: number }) => Promise<unknown>;
  /**
   * Takes back the overrule given ahead, by its id. This and the call above write: each ends once what the page
   * shows is read again, the usage among it, so that a press waits until what it did is on the screen.
   */
  takeBackOverrule: (id: number) => Promise<unknown>;
}

/** Where the page has the events of Agents' from, its one stream. */
export interface PageEvents {
  /** Whether the stream is up. */
  isConnected: boolean;
  /** Calls `listener` with what each event of a name carries, until what this answers is called. */
  addEventListener: (event: string, listener: (data: unknown) => void) => () => void;
}

/** The page's one press that writes (F148), as the page's hook gives it to the ring. */
export interface Press {
  /** Runs `write` as that press, under `key`; while another press of the page waits, it does nothing and answers null. */
  run: (write: () => Promise<unknown>, key: string) => Promise<unknown> | null;
  /** The key that the ring's own press waits under, null while none of its own does. */
  held: string | null;
}
