/**
 * A sign of a row's in a chart's SVG that does something by itself (the mockup's `.itemsbtn`), a button of
 * its own on what may be a button too, as a row is: the focus's ring (`focus-ring.tsx`) and the items'
 * sign. It shows while its row, the `row` around it, has the pointer or the keyboard's focus, or always
 * where it is `on` (dashboard.css, `.rowctl`). Over it the chart's own panel gives way to its title, what
 * a press on it does.
 */

import type { KeyboardEvent, MouseEvent } from 'react';
import { cn } from '@/lib/utils';

/** From the sign's left to that of what takes its press, and that one's width. */
const REACH = 2;
const WIDTH = 16;

export interface RowControlProps {
  sign: string;
  /** It shows whether or not its row is pointed at. */
  on?: boolean;
  /** The sign's left and its baseline. */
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
  testId: string;
}

export function RowControl({ sign, on = false, x, y, top, height, title, onPress, onOver, testId }: RowControlProps) {
  const press = (event: MouseEvent | KeyboardEvent) => {
    event.stopPropagation();
    onPress?.();
  };
  return (
    <g
      className={cn('rowctl', on && 'on')}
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
      data-testid={testId}
    >
      <title>{title}</title>
      <rect x={x - REACH} y={top} width={WIDTH} height={height} className="reach" />
      <text x={x} y={y}>
        {sign}
      </text>
    </g>
  );
}
