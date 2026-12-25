/**
 * The focus's ring in a chart's SVG (F164.7; `lib/dashboard/focus.ts`), a button of its own on what may be
 * a button too, as a row is: at rest on what holds the focus, else there while its row, the `ringed`
 * around it, has the pointer or the keyboard's focus (dashboard.css, `.ringed`). Over it the chart's own
 * panel gives way to its title, what a press on it does.
 */

import type { KeyboardEvent, MouseEvent } from 'react';
import { RING, type Ring } from '@/lib/dashboard/focus';
import { cn } from '@/lib/utils';

/** From the ring's left to that of what takes its press, and that one's width. */
const REACH = 2;
const WIDTH = 16;

interface FocusRingProps {
  ring: Ring;
  /** The ring's left and its baseline. */
  x: number;
  y: number;
  /** The top and the height of its row, which take its press. */
  top: number;
  height: number;
  title: string;
  /** None while the chart drawn is not the view's. */
  onPress: (() => void) | undefined;
  /** The pointer is over it: what the chart draws by the pointer is taken away. */
  onOver: () => void;
}

export function FocusRing({ ring, x, y, top, height, title, onPress, onOver }: FocusRingProps) {
  const press = (event: MouseEvent | KeyboardEvent) => {
    event.stopPropagation();
    onPress?.();
  };
  return (
    <g
      className={cn('ring', ring === 'rest' && 'on')}
      role="button"
      tabIndex={0}
      aria-label={title}
      onClick={press}
      onKeyDown={(event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        press(event);
      }}
      onMouseMove={(event) => {
        event.stopPropagation();
        onOver();
      }}
      data-testid="dashboard.focus-ring"
    >
      <title>{title}</title>
      <rect x={x - REACH} y={top} width={WIDTH} height={height} className="reach" />
      <text x={x} y={y}>
        {RING}
      </text>
    </g>
  );
}
