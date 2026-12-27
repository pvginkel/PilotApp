/** A work item's session log, its overlay in the stage it fills, on a stream and turns the test builds. */

import { useRef } from 'react';
import type { SessionTurn } from '@/hooks/use-session-turns';
import type { TimelineItem } from '@/hooks/use-timeline';
import { SessionLogBody } from '@/components/overlay/session-log-body';
import { SessionLogSheet } from '@/components/overlay/session-log-sheet';
import type { ChatRecord } from '@/lib/chat/records';
import { initialStreamState } from '@/lib/chat/stream-state';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { item } from '@/testing/timeline';
import { writes } from '@/testing/writes';

type Work = NonNullable<TimelineItem['work']>;

/** The session's id, its work item's. */
export const SESSION = '00000000-0000-4000-8000-0000000000b1';
/** When its turns were sent: 20 October 2026 at 11:00 in Amsterdam. */
const SENT_AT = '2026-10-20T09:00:00Z';

/** What the server sent the session's turns, in their order. */
export const sentTurns = (...messages: string[]): SessionTurn[] => messages.map((message, index) => ({ turn: index + 1, author: null, message, at: SENT_AT }));

interface Given {
  work: Work;
  records?: ChatRecord[];
  sent?: SessionTurn[];
  over?: Partial<TimelineItem>;
}

/** The overlay of the session's log: its head and, once its item is read, its log. */
export function SessionLog({ work, records = [], sent, over = {} }: Given) {
  const which = item({ id: SESSION, kind: 'work', form: 'work', title: 'Surveying the stylesheets', work, ...over });
  const body = useRef<HTMLDivElement>(null);
  return (
    <SessionLogSheet sessionId={which.id} item={which} work={work} failed={false} onRetry={writes().retry} body={body}>
      <SessionLogBody item={which} work={work} stream={{ ...initialStreamState, records }} sentTurns={sent} body={body} />
    </SessionLogSheet>
  );
}

const staged = (given: Given) => (
  <InProject>
    <div className="flex h-window flex-col">
      <div className="stage">
        <SessionLog {...given} />
      </div>
    </div>
  </InProject>
);

/** The log by its parts, drawn again as its session goes on. */
export async function logOf(given: Given, around?: Parameters<typeof mount>[1]) {
  const screen = await mount(staged(given), around);
  const part = (name: string) => screen.getByTestId(`session-log.${name}`);
  const sentText = part('sent.text');
  return {
    redraw: (next: Given) => screen.rerender(staged(next)),
    title: screen.getByTestId('overlay.title'),
    sub: screen.getByTestId('overlay.sub'),
    /** The item it is of, in its head. */
    item: part('item'),
    environment: part('environment'),
    environmentIcon: part('environment.icon'),
    body: screen.getByTestId('overlay.body'),
    turns: part('turn'),
    sentTexts: sentText,
    sentEnds: part('sent.end'),
    more: part('sent.text.more'),
    less: part('sent.text.less'),
    failures: screen.getByTestId('chat.failure'),
    cue: part('cue'),
    dots: part('cue').getByTestId('chat.cue.dots'),
    tail: part('tail'),
    /** That a job's Retry placed a new one, under the tail, and the link in it to that one's log. */
    retried: part('retried'),
    retriedLink: part('retried.link'),
    address: screen.getByTestId('address'),
  };
}
