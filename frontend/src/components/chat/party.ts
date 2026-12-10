/**
 * Who answers in a session, as the chat's shared parts draw and name them (design 7 decision 6):
 * the avatar a reply ends on, the composer's field, Stop's title and the cue before a reply's first
 * step. A session's use gives its party.
 */

import type { ComponentProps } from 'react';
import type { Avatar } from '@/components/shared/avatar';

export interface Party {
  /** The avatar a reply of theirs ends on. */
  avatar: ComponentProps<typeof Avatar>['who'];
  /** The composer's field: its label and its placeholder. */
  field: string;
  /** Stop's title, while they answer. */
  stop: string;
  /** The cue of a turn of theirs before its first step. */
  waiting: string;
}

/** Pilot, who answers in each of the project's uses: its chat, a conversation, a work item and a job. */
export const PILOT: Party = {
  avatar: 'pilot',
  field: 'Message Pilot',
  stop: 'Stop Pilot’s answer',
  waiting: 'Waiting for Pilot',
};
