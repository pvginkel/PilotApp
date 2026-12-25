/**
 * The pointer over a chart of the dashboard's (F164.3): on each move the chart is asked what lies at
 * the pointer, in the chart's own coordinates, draws there what follows it and answers the lines of
 * its panel, which is put by the pointer (`pointer-paint.ts`). All of it is drawn by hand into nodes
 * rendered empty (F164.1): a move renders nothing.
 *
 * The page moving under a pointer that stands still, by a scroll or as the chart is drawn anew by the
 * walk's event, is read as a move, so that the panel never says what the pointer has left. With a
 * button held the pointer drags, and reads nothing: the panel is the drag's (`use-chart-window.ts`).
 */

import { useEffect, useLayoutEffect, useState, type MouseEvent, type RefObject } from 'react';
import { paintTip } from '@/components/dashboard/pointer-paint';
import type { Spot, TipLine } from '@/lib/dashboard/pointer';
import { cssPx } from '@/lib/zoom';

/** What a chart draws and says with the pointer at a spot of it: the lines of its panel; with none, as the pointer has left, it takes away what it drew. */
type ReadPointer = (at: Spot | null) => readonly TipLine[];

/** The spot of a chart at `client`, in the window's pixels, `surface` its SVG or a part of it. */
export function spotOn(surface: SVGElement, client: Spot): Spot {
  const { left, top } = (surface.ownerSVGElement ?? surface).getBoundingClientRect();
  return { x: cssPx(client.x - left), y: cssPx(client.y - top) };
}

/** The pointer over one chart: where it stands, and what the chart as last drawn reads there. */
class ChartPointer {
  private over: { surface: SVGElement; client: Spot } | null = null;
  private tip: HTMLElement | null = null;
  private read: ReadPointer = () => [];

  /** The chart drawn anew: what it reads now, and its panel's node. */
  readonly drawn = (read: ReadPointer, tip: HTMLElement | null) => {
    this.read = read;
    this.tip = tip;
    this.stays();
  };

  /** The page moved, or was drawn anew, under a pointer that stands still. */
  readonly stays = () => {
    if (this.over === null) return;
    const { surface, client } = this.over;
    if (!surface.contains(document.elementFromPoint(client.x, client.y))) this.over = null;
    this.show();
  };

  readonly onMouseMove = (event: MouseEvent<SVGElement>) => {
    if (event.buttons !== 0) {
      this.leave();
      return;
    }
    this.over = { surface: event.currentTarget, client: { x: event.clientX, y: event.clientY } };
    this.show();
  };

  /** The panel and what follows the pointer are taken away until it moves again: it has left, or a click leads elsewhere. */
  readonly leave = () => {
    if (this.over === null) return;
    this.over = null;
    this.show();
  };

  private show(): void {
    const { over, tip } = this;
    const lines = this.read(over === null ? null : spotOn(over.surface, over.client));
    if (tip !== null) paintTip(tip, lines, over?.client ?? null);
  }
}

interface Followed {
  /** The handlers of the chart's surface, an SVG element. */
  surface: Pick<ChartPointer, 'onMouseMove'> & { onMouseLeave: () => void };
  leave: () => void;
  /** The chart was drawn anew by hand under it. */
  stays: () => void;
}

/** The spot of `event` on its chart. */
export const spotOf = (event: MouseEvent<SVGElement>): Spot => spotOn(event.currentTarget, { x: event.clientX, y: event.clientY });

/** The pointer over a chart that `read` reads as it is drawn now, `tip` its panel's node, rendered empty and hidden (`dash-tip`). */
export function useChartPointer(tip: RefObject<HTMLDivElement | null>, read: ReadPointer): Followed {
  const [pointer] = useState(() => new ChartPointer());
  useLayoutEffect(() => pointer.drawn(read, tip.current));
  useEffect(() => {
    document.addEventListener('scroll', pointer.stays, { capture: true, passive: true });
    return () => document.removeEventListener('scroll', pointer.stays, { capture: true });
  }, [pointer]);
  return { surface: { onMouseMove: pointer.onMouseMove, onMouseLeave: pointer.leave }, leave: pointer.leave, stays: pointer.stays };
}
