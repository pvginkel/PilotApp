/**
 * What a run's session log says under its turn's end while its nudge is owed (F135.3, F141.3, D381), as
 * its line on the timeline does: the reset of the usage limit it waits for or its next try, with the
 * time, its day with it until that day has come, or that it waits for its nudge, standing still. The
 * line is src/components/timeline/work-nudge.browser.test.tsx's, and that the log is told as the turn
 * ends tests/work/nudge.spec.ts's.
 */

import { createRef } from 'react';
import { expect, test } from 'vitest';
import { SessionLogBody } from '@/components/overlay/session-log-body';
import { SessionLogSheet } from '@/components/overlay/session-log-sheet';
import type { TimelineItem } from '@/hooks/use-timeline';
import { initialStreamState } from '@/lib/chat/stream-state';
import { ended, recordsOf, said, sent } from '@/testing/chat-lines';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { item, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

type Work = NonNullable<TimelineItem['work']>;

const DAY = 24 * 60 * 60_000;
/** What it waits for: noon in Amsterdam on 21 October 2026. */
const AT = '2026-10-21T10:00:00Z';

/** The log of a run whose one turn ended on a `halted:` line. */
async function logged(over: Partial<Work>) {
  const session = work({ state: 'idle', nudge_owed: true, ...over });
  const which = item({ kind: 'work', form: 'work', title: 'Surveying the stylesheets', work: session });
  const records = recordsOf(sent('Survey the stylesheets.'), said('Surveyed half of them.\n\nhalted: before the second half'), ended());
  const body = createRef<HTMLDivElement>();
  const screen = await mount(
    <InProject>
      <div className="flex h-window flex-col">
        <div className="stage">
          <SessionLogSheet sessionId={which.id} item={which} work={session} failed={false} onRetry={writes().retry} body={body}>
            <SessionLogBody item={which} work={session} stream={{ ...initialStreamState, records }} sentTurns={undefined} body={body} />
          </SessionLogSheet>
        </div>
      </div>
    </InProject>,
  );
  const part = (name: string) => screen.getByTestId(`session-log.${name}`);
  return { tail: part('tail'), cue: part('cue'), dots: part('cue').getByTestId('chat.cue.dots') };
}

test.each<{ what: string; over: Partial<Work>; before: string; then: string }>([
  {
    what: 'the reset its line names',
    over: { limit_wait: { kind: 'reset', at: AT } },
    before: 'Waiting for the usage limit’s reset · 21 Oct, 12:00',
    then: 'Waiting for the usage limit’s reset · 12:00',
  },
  {
    what: 'its next try, its line naming no reset',
    over: { limit_wait: { kind: 'retry', at: AT } },
    before: 'Waiting for a usage limit · tries again at 21 Oct, 12:00',
    then: 'Waiting for a usage limit · tries again at 12:00',
  },
  { what: 'its nudge, its line naming no limit', over: {}, before: 'Waiting for its nudge', then: 'Waiting for its nudge' },
])('says under its turn’s end that it waits for $what, standing still, a time with its day until that day has come', async ({ over, before, then }) => {
  // The page's today is the day before.
  stopClock(Date.parse(AT) - DAY);
  const { tail, cue, dots } = await logged(over);
  await expect.element(tail).toHaveTextContent('The turn ended · 11:00');
  await expect.element(cue).toHaveTextContent(before);
  expect(dots.query()).toBeNull();

  // The page left open into the day it names.
  await advance(DAY);
  await expect.element(cue).toHaveTextContent(then);
});
