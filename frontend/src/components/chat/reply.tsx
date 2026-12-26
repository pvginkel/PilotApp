/**
 * The reply to one message, its party's, whoever answers: bare in the column, without F38.2's
 * border, 6px in from either side (D002, over the chat mockup's decision 14) — the steps, the
 * phantom while the turn runs, a failure in red — and its working state, the cue. A finished turn
 * stays as it streamed (decision 10, ruled 2026-10-18). In the chat, an ended turn closes on the
 * party's mark, Pilot's avatar or Claude's mark (F181.7, F178.4), and its time, "· Stopped" by a
 * stopped turn's and "· Failed" in red by a failed one's (F44), then the copy of what the party
 * said in it, its texts as written, a blank line apart, each link of Pilot's own in them the full
 * one (F185.4; reply-copy.tsx).
 */

import { CircleAlert } from 'lucide-react';
import { sentFromHere } from '@/hooks/use-chats';
import { activityOf } from '@/lib/chat/activity';
import { duration } from '@/lib/chat/format';
import type { Phantom } from '@/lib/chat/stream-state';
import type { TurnView } from '@/lib/chat/view';
import { Avatar } from '@/components/shared/avatar';
import { ClaudeMark } from '@/components/shared/claude-mark';
import { Time } from '@/components/shared/time';
import { useNow } from '@/hooks/use-now';
import { cn } from '@/lib/utils';
import type { Party } from './party';
import { PhantomReply } from './phantom-reply';
import { ReplyCopy } from './reply-copy';
import { ReplySteps } from './reply-steps';
import { StepLine } from './step-line';
import { WorkingCue } from './working-cue';

const fadeIn = 'animate-fade-in opacity-0';

export function ReplyBody({
  turn,
  phantom,
  liveFrom,
  streamed,
}: {
  turn: TurnView;
  phantom: Phantom | null;
  liveFrom: number | null;
  /** The text records this client saw stream in as the phantom. */
  streamed?: ReadonlySet<number>;
}) {
  const running = turn.state === 'running';
  const fresh = (seq: number) => liveFrom != null && seq >= liveFrom;

  return (
    <section className="mx-1.5 flex min-w-0 flex-col" data-turn={turn.turn} data-testid="chat.reply">
      <ReplySteps steps={turn.steps} liveFrom={liveFrom} streamed={streamed} />
      {running && phantom && <PhantomReply phantom={phantom} />}
      {turn.failure && (
        <div className={cn('mt-1', turn.endedAt && fresh(turn.lastSeq) && fadeIn)} data-testid="chat.failure">
          <StepLine icon={<CircleAlert className="size-3.5" aria-hidden />} tone="error" className="whitespace-normal [&>span]:whitespace-normal">
            {turn.failure}
          </StepLine>
        </div>
      )}
    </section>
  );
}

interface CueProps {
  party: Party;
  /** The turn in flight. */
  turn: TurnView;
  phantom: Phantom | null;
}

/** The cue of the turn in flight, counted as this page's clock goes, from Send where this page sent the turn's message (use-chats.ts). */
export function ReplyCue({ sessionId, ...cue }: CueProps & { sessionId: string }) {
  return <CueAt {...cue} now={useNow()} pressedAt={sentFromHere(sessionId, cue.turn.turn)} />;
}

interface CueAtProps extends CueProps {
  /** The wall clock. */
  now: number;
  /** When this page's person pressed Send for the turn's message; none where this page did not send it. */
  pressedAt: number | undefined;
}

/**
 * The cue as it stands at `now`: what the turn is doing, a thinking block under way with the time since
 * the turn's message was sent: by this page's clock where this page sent it, else by the
 * message's record, else, where no person sent one, from the turn's first record; a wait on a
 * background task with the time since the model's turn ended on it.
 */
export function CueAt({ party, turn, phantom, now, pressedAt }: CueAtProps) {
  const activity = activityOf(turn, phantom, party.waiting);
  if (activity.since !== undefined) {
    return <WorkingCue activity={{ ...activity, phase: `${activity.phase} · ${duration(now - Date.parse(activity.since))}` }} />;
  }
  if (activity.kind !== 'thinking') return <WorkingCue activity={activity} />;
  const since = pressedAt ?? Date.parse(turn.person?.at ?? turn.startedAt);
  return <WorkingCue activity={{ ...activity, phase: `Thinking · ${duration(now - since)}` }} />;
}

/** The party's reply in the chat: its body, the cue while its turn runs, and its end once it has ended. */
export function Reply({
  sessionId,
  party,
  turn,
  phantom,
  liveFrom,
  streamed,
}: {
  /** The chat's session, whose turn it is. */
  sessionId: string;
  /** Who answers. */
  party: Party;
  turn: TurnView;
  phantom: Phantom | null;
  liveFrom: number | null;
  streamed?: ReadonlySet<number>;
}) {
  const said = turn.steps.flatMap((step) => (step.kind === 'text' ? [step.text.trim()] : [])).join('\n\n');
  return (
    <div className="flex min-w-0 flex-col" data-testid="chat.answer">
      <ReplyBody turn={turn} phantom={phantom} liveFrom={liveFrom} streamed={streamed} />
      {turn.state === 'running' ? (
        <div className="mx-1.5">
          <ReplyCue sessionId={sessionId} party={party} turn={turn} phantom={phantom} />
        </div>
      ) : (
        turn.endedAt !== undefined && (
          <div className="mx-1.5 mt-1.5 flex items-center gap-1.5 text-xs text-muted-foreground" data-testid="chat.answer.end">
            {party.mark === 'pilot' ? <Avatar who="pilot" size="xs" /> : <ClaudeMark />}
            <Time at={turn.endedAt} format="clock" />
            {turn.state === 'interrupted' && <span>· Stopped</span>}
            {turn.state === 'failed' && <span className="text-destructive-text">· Failed</span>}
            {/* Its links are read once the turn has ended, which alone shows it: a link still streaming is no link yet. */}
            {said !== '' && <ReplyCopy said={said} />}
          </div>
        )
      )}
    </div>
  );
}
