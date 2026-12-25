/** The sign of a kind of event (`lib/dashboard/events.ts`; the mockup's `events.js`, `signIcon`) beside its name, which says it: in the danger colour for one that counts as an error. */

import { SIGN_RADIUS, signOf } from '@/lib/dashboard/events';
import { cn } from '@/lib/utils';

/** Its side, in pixels. */
const SIZE = 15;
/** The room of a disc's radius with its ring. */
const HALF = (SIZE * SIGN_RADIUS) / 13;

export function EventSign({ kind, isError }: { kind: string; isError: boolean }) {
  const sign = signOf(kind);
  switch (sign.shape) {
    case 'cross':
      return (
        <span className="evicon miss" aria-hidden="true" data-testid="dashboard.event-sign">
          ✕
        </span>
      );
    case 'hatch':
      return <span className="evicon wait" aria-hidden="true" data-testid="dashboard.event-sign" />;
    case 'disc':
      return (
        <svg className={cn('evicon evsign', isError && 'err')} width={SIZE} height={SIZE} viewBox={`${-HALF} ${-HALF} ${2 * HALF} ${2 * HALF}`} aria-hidden="true" data-testid="dashboard.event-sign">
          <circle r={SIGN_RADIUS} className="evdisc" />
          <path d={sign.glyph} className={cn('evglyph', sign.dot && 'dot')} />
        </svg>
      );
    default: {
      const unknown: never = sign;
      return unknown;
    }
  }
}
