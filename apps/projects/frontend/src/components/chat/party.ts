/**
 * Who answers in a session, as the chat's shared parts draw and name them (design 7 decision 6):
 * the mark a reply ends on, the composer's field, Stop's title and the cue before a reply's first
 * step. A session's use gives its party.
 */

export interface Party {
  /** What a reply of theirs ends on: Pilot's avatar, or Claude's mark (F178.4). */
  mark: 'pilot' | 'claude';
  /** The composer's field: its name for a screen reader. */
  field: string;
  /** Stop's title, while they answer. */
  stop: string;
  /** The cue of a turn of theirs before its first step. */
  waiting: string;
}

/** Pilot, who answers in each of the project's uses — its chat, a conversation, a work item and a job — and in a chat of Chat's with Pilot (F181.7). */
export const PILOT: Party = {
  mark: 'pilot',
  field: 'Message Pilot',
  stop: 'Stop Pilot’s answer',
  waiting: 'Waiting for Pilot',
};

/** Claude, who answers in a chat of Chat's in an environment (F178.4, F181.7). */
export const CLAUDE: Party = {
  mark: 'claude',
  field: 'Message Claude',
  stop: 'Stop Claude’s answer',
  waiting: 'Waiting for Claude',
};
