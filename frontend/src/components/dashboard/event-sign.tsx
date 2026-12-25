/** The sign of a kind of event (`lib/dashboard/events.ts`; the mockup's `events.js`, `signIcon`) beside its name, which says it: in the danger colour for one that counts as an error. */

import { SIGN_RADIUS, signOf } from '@/lib/dashboard/events';
import { cn } from '@/lib/utils';

/** Its side, in pixels: beside a kind's name, and in the reader. */
const SIZE = 15;
export const SIGN_SMALL = 13;
/** The room of a disc's radius with its ring, at any size. */
const HALF = (SIZE * SIGN_RADIUS) / 13;

export function EventSign({ kind, isError, size = SIZE }: { kind: string; isError: boolean; size?: typeof SIZE | typeof SIGN_SMALL }) {
  const sign = signOf(kind);
  const small = size === SIGN_SMALL && 'small';
  switch (sign.shape) {
    case 'cross':
      return (
        <span className={cn('evicon miss', small)} aria-hidden="true" data-testid="dashboard.event-sign">
          ✕
        </span>
      );
    case 'hatch':
      return <span className={cn('evicon wait', small)} aria-hidden="true" data-testid="dashboard.event-sign" />;
    case 'disc':
      return (
        <svg className={cn('evicon evsign', isError && 'err')} width={size} height={size} viewBox={`${-HALF} ${-HALF} ${2 * HALF} ${2 * HALF}`} aria-hidden="true" data-testid="dashboard.event-sign">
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
