/**
 * The gestures that move a chart's window (F164.5; the mockup's `zoom.js`), and the tools' presses in
 * the card's bar (`window-tools.tsx`): a drag over the plot zooms to what it takes in, under a brush
 * with a panel of its own; a right-button drag pans; Ctrl or Cmd with the wheel zooms about the
 * pointer, and Shift with it, or a sideways wheel, pans. A right click that does not drag does
 * nothing. The chart says which windows its line has (`WindowLine`); on one with no line, whose values
 * come round again, a drag does nothing either, and its release opens nothing.
 *
 * A gesture holds its window here, outside React (F164.1): the chart is drawn in it by hand, a frame
 * at a time, with the bar's words of what is in view, and as the gesture ends the window is written
 * to the view once, in place of its entry. A turn of the wheel ends as it has rested, or at the next
 * press or key. The chart stays as the gesture took it until then: figures read again under it, by
 * the walk's event, are drawn as it ends. A gesture is let go, its window with it, where the view
 * goes to another place under it, or out of sight.
 */

import { useLayoutEffect, useState, type PointerEvent as ReactPointerEvent, type SyntheticEvent } from 'react';
import { useScreenInView } from '@/hooks/use-screens';
import type { Spot, TipLine } from '@/lib/dashboard/pointer';
import { onLine, panned, sameZoom, scaled, wheelScale, type Span, type WindowLine, type Zoom } from '@/lib/dashboard/window';
import { swallow } from '@/lib/swallow';
import { cssPx } from '@/lib/zoom';

/** The pointer's travel that makes a press a drag, in the page's pixels. */
const DRAG = 5;

/** How long the wheel rests before its turn has ended, in milliseconds. */
const REST = 400;

/** The keys held with the wheel, which end no turn of it. */
const HELD_KEYS = ['Control', 'Meta', 'Shift', 'Alt'];

/** What a drag that zooms draws: the stretch of the chart it takes in, from one x to the other, and its panel by the pointer at `client`. */
interface Brush {
  from: number;
  to: number;
  lines: readonly TipLine[];
  client: Spot;
}

/** The chart as the page has it drawn, which a gesture moves by hand. */
interface WindowedPlot {
  /** Its plot's sides, in its own coordinates. */
  left: number;
  right: number;
  /** Its spot at `client`, in the window's pixels. */
  spot: (client: Spot) => Spot;
  /** Draws it in the window `zoom`. */
  draw: (zoom: Zoom) => void;
  /** Draws it as the page has it. */
  redraw: () => void;
  /** Draws the brush, in place of what follows the pointer, or takes it away. */
  brush: (brush: Brush | null) => void;
}

/** The view a chart's window is of: its line, none where it has no window, the window drawn, and its writing, none while the chart drawn is not the view's. */
interface WindowedView {
  line: WindowLine | null;
  zoom: Zoom;
  /** Takes the window `zoom` into the view, `zoomed` where it is a step Undo goes back over. */
  write: ((zoom: Zoom, zoomed: boolean) => void) | null;
}

/** A chart as a gesture took it, and the window the gesture has come to. */
interface Held {
  line: WindowLine;
  plot: WindowedPlot;
  span: Span;
  /** The window drawn, and the frame that draws the next one. */
  drawn: Zoom;
  frame: number;
}

interface Gesture {
  /** Its window is the view's from here on. */
  end: () => void;
  /** Its window is let go. */
  drop: () => void;
  /** The wheel turned on, in a turn of the wheel alone. */
  turn?: (event: WheelEvent, zooms: boolean) => void;
}

const clientOf = ({ clientX, clientY }: MouseEvent): Spot => ({ x: clientX, y: clientY });

/** The place on its line at `client`, in the window the chart is drawn in, held inside the plot. */
function placeAt({ line, plot, drawn }: Held, client: Spot): number {
  const [from, to] = line.spanOf(drawn);
  const x = Math.max(plot.left, Math.min(plot.spot(client).x, plot.right));
  return from + ((x - plot.left) / (plot.right - plot.left)) * (to - from);
}

/** The x on the chart of `place`, inside the plot. */
function xAt({ line, plot, drawn }: Held, place: number): number {
  const [from, to] = line.spanOf(drawn);
  return plot.left + Math.max(0, Math.min((place - from) / (to - from), 1)) * (plot.right - plot.left);
}

/** How far `px`, in the window's pixels, goes on its line. */
function along({ line, plot, drawn }: Held, px: number): number {
  const [from, to] = line.spanOf(drawn);
  return (cssPx(px) / (plot.right - plot.left)) * (to - from);
}

/** Follows a press to its release: `move` on each move once it is a drag, then `release`, or `cancel` where the browser takes the pointer. The answer stops following it. */
function followPress(press: Spot, use: { move: (client: Spot) => void; release: (dragged: boolean) => void; cancel: () => void }): () => void {
  let dragged = false;
  const move = (event: PointerEvent) => {
    dragged ||= cssPx(Math.hypot(event.clientX - press.x, event.clientY - press.y)) > DRAG;
    if (dragged) use.move(clientOf(event));
  };
  const release = () => use.release(dragged);
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', release);
  window.addEventListener('pointercancel', use.cancel);
  return () => {
    window.removeEventListener('pointermove', move);
    window.removeEventListener('pointerup', release);
    window.removeEventListener('pointercancel', use.cancel);
  };
}

/** A chart's window as its gestures and its tools move it: one for a view, which the chart and the bar's tools share. */
export class ChartWindow {
  private view: WindowedView = { line: null, zoom: null, write: null };
  private plot: WindowedPlot | null = null;
  /** The bar's words of what is in view, a node rendered empty. */
  private words: HTMLElement | null = null;
  private gesture: Gesture | null = null;
  /** The page laid the chart out anew under the gesture. */
  private owed = false;
  /** The stretch the last move came to, which its window rounds to what the chart draws: small steps add up. */
  private reached: { line: WindowLine; zoom: Zoom; span: Span } | null = null;

  /** The view as the page has it now. */
  readonly viewed = (view: WindowedView) => {
    this.view = view;
    if (this.gesture === null) this.say(view.line, view.zoom);
  };

  /** The chart as the page has it now; none where there is none drawn, which ends a gesture on it. */
  readonly plotted = (plot: WindowedPlot | null) => {
    this.plot = plot;
    if (plot === null) this.drop();
  };

  /** The page laid the chart out anew: drawn, or as the gesture that holds it ends. */
  readonly laidOut = () => {
    if (this.gesture === null) this.plot?.redraw();
    else this.owed = true;
  };

  /** The bar's node of what is in view. */
  readonly wordsIn = (words: HTMLElement | null) => {
    this.words = words;
  };

  /** Follows the wheel over `element`, which holds the chart; the answer stops. */
  readonly over = (element: HTMLElement) => {
    element.addEventListener('wheel', this.wheel, { passive: false });
    return () => element.removeEventListener('wheel', this.wheel);
  };

  /** A press on the chart's plot: a drag of the left button zooms, one of the right button pans. */
  readonly press = (event: ReactPointerEvent) => {
    if (event.button !== 0 && event.button !== 2) return;
    this.gesture?.end();
    const { plot, view } = this;
    if (plot === null) return;
    const held = view.line === null || view.write === null ? null : this.take(view.line, plot);
    const press = clientOf(event.nativeEvent);
    if (event.button === 0) this.gesture = this.brushing(press, plot, held);
    else if (held !== null) this.gesture = this.panning(press, held);
  };

  /** The browser's menu over the chart, which a right button's press opens: none where that button pans. */
  readonly menu = (event: SyntheticEvent) => {
    if (this.view.line !== null) event.preventDefault();
  };

  /** The window moved along by `by` of its width; made `by` times as wide; all of the axis. */
  readonly panBy = (by: number) => this.set((span) => panned(span, by * (span[1] - span[0])), false);
  readonly scaleBy = (by: number) => this.set((span) => scaled(span, by), true);
  readonly fit = () => this.set((_, line) => line.whole, true);

  /** The gesture under way is let go. */
  readonly drop = () => this.gesture?.drop();

  private readonly wheel = (event: WheelEvent) => {
    const zooms = event.ctrlKey || event.metaKey;
    const { plot, view } = this;
    if (view.line === null || !(zooms || event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY))) return;
    event.preventDefault();
    if (this.gesture === null && plot !== null && view.write !== null) this.gesture = this.turning(this.take(view.line, plot));
    this.gesture?.turn?.(event, zooms);
  };

  /** A drag that zooms into what it takes in, once it goes along the axis; on a chart with no window it does nothing. Its release is never a click. */
  private brushing(press: Spot, plot: WindowedPlot, held: Held | null): Gesture {
    const from = held === null ? 0 : placeAt(held, press);
    let zooms = false;
    const move = (client: Spot) => {
      if (held === null) return;
      zooms = cssPx(Math.abs(client.x - press.x)) > DRAG;
      if (!zooms) {
        plot.brush(null);
        return;
      }
      const { line, drawn } = held;
      const to = placeAt(held, client);
      held.span = onLine(line, line.covering([Math.min(from, to), Math.max(from, to)]));
      const into = line.zoomOf(held.span);
      const [start, end] = line.spanOf(into);
      plot.brush({ from: xAt(held, start), to: xAt(held, end), lines: line.brushed(into, drawn), client });
    };
    const drop = () => {
      stop();
      plot.brush(null);
      this.letGo(false);
    };
    const end = () => {
      if (held === null || !zooms) {
        drop();
        return;
      }
      stop();
      plot.brush(null);
      this.keep(held, true);
    };
    const release = (dragged: boolean) => {
      if (dragged) swallow('click');
      end();
    };
    const stop = followPress(press, { move, release, cancel: drop });
    return { end, drop };
  }

  /** A drag that pans: the window moves with the pointer from where the drag began. Its release opens no menu. */
  private panning(press: Spot, held: Held): Gesture {
    const { span } = held;
    const move = (client: Spot) => {
      document.body.classList.add('dash-grabbing');
      this.move(held, panned(span, along(held, press.x - client.x)));
    };
    const stop = () => {
      unfollow();
      document.body.classList.remove('dash-grabbing');
    };
    const end = () => {
      stop();
      this.keep(held, false);
    };
    const drop = () => {
      stop();
      cancelAnimationFrame(held.frame);
      this.letGo(true);
    };
    const release = (dragged: boolean) => {
      if (dragged) swallow('contextmenu');
      end();
    };
    const unfollow = followPress(press, { move, release, cancel: drop });
    return { end, drop };
  }

  /** A turn of the wheel, notch after notch, until it rests: one move of the window, a step for Undo where any of it zoomed. */
  private turning(held: Held): Gesture {
    let zoomed = false;
    let resting: ReturnType<typeof setTimeout> | undefined;
    const stop = () => {
      clearTimeout(resting);
      window.removeEventListener('pointerdown', end, true);
      window.removeEventListener('keydown', key, true);
    };
    const end = () => {
      stop();
      this.keep(held, zoomed);
    };
    const drop = () => {
      stop();
      cancelAnimationFrame(held.frame);
      this.letGo(true);
    };
    const key = (event: KeyboardEvent) => {
      if (!HELD_KEYS.includes(event.key)) end();
    };
    window.addEventListener('pointerdown', end, true);
    window.addEventListener('keydown', key, true);
    const turn = (event: WheelEvent, zooms: boolean) => {
      clearTimeout(resting);
      resting = setTimeout(end, REST);
      zoomed ||= zooms;
      this.move(held, zooms ? scaled(held.span, wheelScale(event.deltaY), placeAt(held, clientOf(event))) : panned(held.span, along(held, event.deltaX || event.deltaY)));
    };
    return { end, drop, turn };
  }

  /** The stretch of `line` the window drawn is, as the last move left it. */
  private at(line: WindowLine): Span {
    const { reached, view } = this;
    return reached !== null && reached.line === line && sameZoom(reached.zoom, view.zoom) ? reached.span : line.spanOf(view.zoom);
  }

  private take(line: WindowLine, plot: WindowedPlot): Held {
    return { line, plot, span: this.at(line), drawn: this.view.zoom, frame: 0 };
  }

  /** The gesture's window moved to `span`, the chart drawn there in the next frame. */
  private move(held: Held, span: Span): void {
    held.span = onLine(held.line, span);
    if (held.frame !== 0) return;
    held.frame = requestAnimationFrame(() => {
      held.frame = 0;
      const zoom = held.line.zoomOf(held.span);
      if (sameZoom(zoom, held.drawn)) return;
      held.drawn = zoom;
      held.plot.draw(zoom);
      this.say(held.line, zoom);
    });
  }

  /** The gesture ends on its window, which is written to the view where it is another. */
  private keep(held: Held, zoomed: boolean): void {
    cancelAnimationFrame(held.frame);
    const zoom = held.line.zoomOf(held.span);
    this.reached = { line: held.line, zoom, span: held.span };
    const { write } = this.view;
    if (write === null || sameZoom(zoom, this.view.zoom)) {
      this.letGo(!sameZoom(held.drawn, zoom));
      return;
    }
    this.gesture = null;
    this.owed = false;
    write(zoom, zoomed);
  }

  /** The gesture ends with the view's window as it was, the chart drawn in it again where it `moved`, or was laid out meanwhile. */
  private letGo(moved: boolean): void {
    this.gesture = null;
    if (moved || this.owed) this.plot?.redraw();
    this.owed = false;
    this.say(this.view.line, this.view.zoom);
  }

  private set(to: (span: Span, line: WindowLine) => Span, zoomed: boolean): void {
    const { line, zoom, write } = this.view;
    if (line === null || write === null) return;
    const span = onLine(line, to(this.at(line), line));
    const next = line.zoomOf(span);
    this.reached = { line, zoom: next, span };
    if (!sameZoom(next, zoom)) write(next, zoomed);
  }

  private say(line: WindowLine | null, zoom: Zoom): void {
    const { words } = this;
    const said = line === null ? '' : line.words(zoom);
    if (words === null || words.title === said) return;
    words.textContent = said;
    words.title = said;
  }
}

/** The window of the view's chart, `place` the one it lies in, which a gesture ends with. */
export function useChartWindow(view: WindowedView, place: string): ChartWindow {
  const [chartWindow] = useState(() => new ChartWindow());
  const inView = useScreenInView();
  useLayoutEffect(() => chartWindow.viewed(view));
  useLayoutEffect(() => chartWindow.drop, [chartWindow, place, inView]);
  return chartWindow;
}
