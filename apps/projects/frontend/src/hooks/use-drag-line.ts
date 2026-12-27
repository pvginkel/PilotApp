/**
 * A drag line (shared.css, `.drag-line`): the divider over the edge of what it sizes, which,
 * dragged or moved `STEP` px a press by the arrow keys while it has the focus, sets that width
 * between its bounds, which its use keeps. Its use gives the width kept, the bounds, which side of
 * the line stands what it sizes, and how a width is kept, and draws the line with the props given
 * back, its own name and test id beside them: the side panel's (`PanelDivider`, F133) and the
 * lists' (`ListDivider`, F175.7). A width outside the bounds is held in to them as it is drawn and
 * stays kept as it was; a press that moved nothing keeps nothing.
 */

import { useRef, useState, type HTMLAttributes, type KeyboardEvent, type PointerEvent } from 'react';
import { cssPx } from '@/lib/zoom';

/** How far an arrow key moves a drag line. */
const STEP = 16;

interface DragLineUse {
  /** The width kept, none until the use can tell it. */
  kept: number | null;
  /** The narrowest width it sets. */
  least: number;
  /** The widest, none until measured. */
  most: number | null;
  /** Which side of the line stands what it sizes: a drag away from it widens it. */
  sizes: 'left' | 'right';
  keep: (width: number) => void;
}

interface DragLine {
  /** The width drawn: the one dragged to, else the one kept, held in to the bounds; none until both are told. */
  width: number | null;
  /** Whether it is being dragged. */
  dragging: boolean;
  /** The line's props: its role and value for a screen reader, its focus, and its pointer's and keys' handlers. */
  line: HTMLAttributes<HTMLDivElement> & { 'data-dragging'?: '' };
}

/** `width` held in to the bounds, a whole number of pixels. */
export function heldWidth(width: number, least: number, most: number): number {
  return Math.round(Math.max(least, Math.min(width, most)));
}

export function useDragLine({ kept, least, most, sizes, keep }: DragLineUse): DragLine {
  // While dragged: where the pointer went down and the width then; and the width it asks for now.
  const drag = useRef<{ x: number; width: number } | null>(null);
  const [dragged, setDragged] = useState<number | null>(null);
  // A move to the right widens what stands at the line's left, and narrows what stands at its right.
  const wider = sizes === 'left' ? 1 : -1;

  const held = (width: number) => heldWidth(width, least, most!);
  const width = kept === null || most === null ? null : held(dragged ?? kept);

  const asked = (event: PointerEvent) => drag.current!.width + wider * cssPx(event.clientX - drag.current!.x);
  const start = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 || width === null) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { x: event.clientX, width };
    setDragged(width);
  };
  const move = (event: PointerEvent) => {
    if (drag.current !== null) setDragged(asked(event));
  };
  const end = (event: PointerEvent) => {
    if (drag.current === null) return;
    const to = held(asked(event));
    // A press that moved nothing keeps no width held in for want of room.
    if (to !== drag.current.width) keep(to);
    drag.current = null;
    setDragged(null);
  };
  const cancel = () => {
    drag.current = null;
    setDragged(null);
  };
  const step = (event: KeyboardEvent) => {
    const by = event.key === 'ArrowRight' ? wider * STEP : event.key === 'ArrowLeft' ? -wider * STEP : 0;
    if (by === 0 || width === null) return;
    event.preventDefault();
    const to = held(width + by);
    if (to !== width) keep(to);
  };

  return {
    width,
    dragging: dragged !== null,
    line: {
      role: 'separator',
      'aria-orientation': 'vertical',
      'aria-valuenow': width ?? undefined,
      'aria-valuemin': least,
      'aria-valuemax': most ?? undefined,
      tabIndex: 0,
      'data-dragging': dragged !== null ? '' : undefined,
      onPointerDown: start,
      onPointerMove: move,
      onPointerUp: end,
      onPointerCancel: cancel,
      onKeyDown: step,
    },
  };
}
