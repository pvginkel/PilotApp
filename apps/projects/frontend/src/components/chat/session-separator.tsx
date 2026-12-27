/**
 * The chat's dividers, the timeline mockup's, a line each side of the words: where a chat closed,
 * the line its use draws, the project chat's "Chat closed · <time>" (F130.1), a conversation's
 * "Conversation closed · <time>" (F150.12), its cause not shown, and the definition chat's closed
 * at Create project the line alone, with no label; Chat's run closing, "Stopped · <time>" (F180.2),
 * and the next resuming it, "Resumed · <time>" (F180.3), the time alone today and with its
 * weekday, day and month before it on an earlier day; and a day's first message, the day (F38.2).
 */

import { Time } from '@/components/shared/time';
import { useToday } from '@/hooks/use-today';
import type { CloseCause } from '@/lib/chat/records';
import { dividerFormat } from '@/lib/utils/time-format';

/** The line a use draws where a session of it closed: the project chat's, a conversation's, or Chat's Stopped divider. */
export type ClosedLine = 'chat' | 'conversation' | 'stopped';

const CALLED: Record<Exclude<ClosedLine, 'stopped'>, string> = { chat: 'Chat', conversation: 'Conversation' };

const LINE =
  'my-2 flex items-center gap-3 text-xs whitespace-nowrap text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border';

export function SessionSeparator({ at, cause, line }: { at: string; cause: CloseCause; line: ClosedLine }) {
  if (cause === 'created') return <hr className="my-2 border-border" data-testid="chat.closed" data-cause={cause} />;
  if (line === 'stopped') return <RunDivider words="Stopped" at={at} testId="chat.closed" cause={cause} />;
  return (
    <div className={LINE} data-testid="chat.closed" data-cause={cause}>
      <span>
        {CALLED[line]} closed · <Time at={at} format="clock" />
      </span>
    </div>
  );
}

/** Where a chat of Chat's stopped or resumed. */
export function RunDivider({ words, at, testId, cause }: { words: 'Stopped' | 'Resumed'; at: string; testId: string; cause?: CloseCause }) {
  const today = useToday();
  return (
    <div className={LINE} data-testid={testId} data-cause={cause}>
      <span>
        {words} · <Time at={at} format={dividerFormat(at, today)} />
      </span>
    </div>
  );
}

export function DateDivider({ label }: { label: string }) {
  return (
    <div
      className="mt-2 flex items-center gap-3 text-xs font-semibold whitespace-nowrap text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border"
      data-testid="chat.day"
    >
      {label}
    </div>
  );
}
