/**
 * The working state (ruling 6), in place of F40.2's box: DesignAssistant's cue
 * (progress-indicator.tsx), dots animated one at a time beside the phase. It is the reply's
 * current line, so its icon and words line up with the step lines above it. Still, it has no dots,
 * its icon and its words alone: a work item's line on the timeline, whose one motion is its head's
 * pulse, and a session log that runs no turn (D167). A phase that leads up to a time closes on it,
 * its day with it where it is not the viewer's today, and wraps where its line is too narrow, so
 * that the time is never cut.
 */

import { useEffect, useRef } from 'react';
import { Bot, Brain, Hourglass, PenLine, Power, Wrench } from 'lucide-react';
import { Time } from '@/components/shared/time';
import { useToday } from '@/hooks/use-today';
import type { Activity, ActivityKind } from '@/lib/chat/activity';
import { wordsText, type Words } from '@/lib/chat/tools';
import { cn } from '@/lib/utils';
import { clockFormat } from '@/lib/utils/time-format';
import { StepWords } from './step-words';

const ICON: Record<ActivityKind, typeof Brain> = {
  waiting: Hourglass,
  starting: Power,
  thinking: Brain,
  writing: PenLine,
  tool: Wrench,
  agent: Bot,
  working: Hourglass,
};

/** DesignAssistant's timings: a 400 ms pulse per dot, the next dot a different one. */
const CYCLE = 400;

function useDotLoop(active: boolean) {
  const refs = [useRef<HTMLSpanElement>(null), useRef<HTMLSpanElement>(null), useRef<HTMLSpanElement>(null)];
  useEffect(() => {
    if (!active) return;
    let stopped = false;
    let last = -1;
    let anims: Animation[] = [];
    const next = () => {
      if (stopped) return;
      const candidates = [0, 1, 2].filter((i) => i !== last);
      const idx = candidates[Math.floor(Math.random() * candidates.length)]!;
      last = idx;
      const el = refs[idx]?.current;
      if (!el) return;
      const fade = el.animate(
        [{ opacity: 0.5 }, { opacity: 1, offset: 50 / CYCLE }, { opacity: 1, offset: 350 / CYCLE }, { opacity: 0.5 }],
        { duration: CYCLE, easing: 'ease-in-out', fill: 'forwards' },
      );
      const squish = el.animate([{ transform: 'scaleY(1)' }, { transform: 'scaleY(0.4)', offset: 0.5 }, { transform: 'scaleY(1)' }], {
        duration: CYCLE,
        easing: 'ease-in-out',
        fill: 'forwards',
      });
      anims = [fade, squish];
      fade.onfinish = next;
    };
    next();
    return () => {
      stopped = true;
      for (const a of anims) a.cancel();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the refs are stable
  }, [active]);
  return refs;
}

interface WorkingCueProps {
  activity: Activity;
  /** Words in the phase's place, their code in the mono face: a work item's running step. */
  words?: Words[] | null;
  /** Its dots dance; false, it stands still. */
  animate?: boolean;
}

export function WorkingCue({ activity, words = null, animate = true }: WorkingCueProps) {
  const dots = useDotLoop(animate);
  const Icon = ICON[activity.kind];
  return (
    <div className="flex min-w-0 items-center gap-2 py-0.5 text-sm leading-5 text-muted-foreground" data-working data-testid="chat.cue">
      {/* Beside the first of a wrapping phase's lines. */}
      <span className={cn('flex w-4 flex-none items-center justify-center', activity.at === undefined ? 'h-4' : 'h-5 self-start')}>
        <Icon className="size-3.5" aria-hidden />
      </span>
      {words === null ? (
        <span className={cn('min-w-0', activity.at === undefined && 'truncate')}>
          {activity.phase}
          {activity.at !== undefined && <PhaseTime at={activity.at} />}
        </span>
      ) : (
        <span className="min-w-0 truncate" title={wordsText(words)}>
          <StepWords words={words} />
        </span>
      )}
      {animate && (
        <span className="inline-flex flex-none translate-y-px items-center gap-0.5" aria-hidden data-testid="chat.cue.dots">
          {dots.map((ref, i) => (
            <span key={i} ref={ref} className="inline-block size-1.5 origin-bottom rounded-full bg-muted-foreground/70 opacity-50" />
          ))}
        </span>
      )}
    </div>
  );
}

/** The time a phase leads up to, after a space, its day and its clock never broken over two lines. */
function PhaseTime({ at }: { at: string }) {
  const today = useToday();
  return (
    <>
      {' '}
      <span className="whitespace-nowrap">
        <Time at={at} format={clockFormat(at, today)} />
      </span>
    </>
  );
}
