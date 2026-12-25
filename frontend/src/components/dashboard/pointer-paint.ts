/**
 * What follows the pointer over a chart, drawn by hand (F164.1) into nodes React renders empty: the
 * pointer's panel, held in the window, the chart's crosshair, with the dot under the pointer larger
 * and brighter over its own, and the brush of a drag that zooms.
 */

import { tipSpot, type CrossLine, type Spot, type TipLine } from '@/lib/dashboard/pointer';
import { cn } from '@/lib/utils';
import { cssPx } from '@/lib/zoom';
import { line, node } from './svg-node';

/** An HTML element of the class, with what it holds. */
function box(name: 'div' | 'span', className: string, ...children: (Node | string)[]): HTMLElement {
  const element = document.createElement(name);
  element.className = className;
  element.append(...children);
  return element;
}

function tipLine(each: TipLine): HTMLElement {
  switch (each.kind) {
    case 'head':
      return box('div', each.inner ? 't inner' : 't', each.words);
    case 'note':
      return box('div', 'note', each.words);
    case 'marker':
      return box('div', each.shift ? 'marker shift' : 'marker', each.words);
    case 'event':
      return box('div', cn('r', each.isError && 'err', !each.drawn && 'off'), box('span', 'k', each.name), box('span', 'v', each.words));
    case 'figure': {
      const swatch = each.fill === undefined ? [] : [box('span', 'sw')];
      for (const hue of swatch) hue.style.background = each.fill!;
      return box('div', each.tone === undefined ? 'r' : `r ${each.tone}`, box('span', 'k', ...swatch, each.name), box('span', 'v', each.words));
    }
    default: {
      const unknown: never = each;
      return unknown;
    }
  }
}

/** The pointer's panel `tip` with `lines` by the pointer at `client`, in the window's pixels; gone where it has none. */
export function paintTip(tip: HTMLElement, lines: readonly TipLine[], client: Spot | null): void {
  tip.hidden = client === null || lines.length === 0;
  tip.replaceChildren(...lines.map(tipLine));
  if (client === null || lines.length === 0) return;
  const { x, y } = tipSpot(
    { x: cssPx(client.x), y: cssPx(client.y) },
    { width: tip.offsetWidth, height: tip.offsetHeight },
    { width: cssPx(window.innerWidth), height: cssPx(window.innerHeight) },
  );
  tip.style.left = `${x}px`;
  tip.style.top = `${y}px`;
}

/** The dot under the pointer: its middle, its size and its hue. */
interface HotDot {
  x: number;
  y: number;
  radius: number;
  fill: string;
}

/** The crosshair's `lines` in `cross`, in place of what it held, and the dot `dot` under the pointer. */
export function paintCross(cross: SVGGElement, lines: readonly CrossLine[], dot: HotDot | null = null): void {
  const grown = dot === null ? 0 : dot.radius * 1.9 + 0.6;
  cross.replaceChildren(
    ...lines.flatMap(({ x, top, bottom, on, label }) => [
      line(x, x, top, bottom, on ? 'cross on' : 'cross'),
      ...(label === null ? [] : [node('text', { x: label.x, y: label.y, class: 'crosslab', 'text-anchor': 'middle', 'data-testid': 'dashboard.cross.words' }, label.words)]),
    ]),
    ...(dot === null
      ? []
      : [
          node('circle', { cx: dot.x, cy: dot.y, r: grown, class: 'hotdot', style: `fill:${dot.fill}` }),
          node('circle', { cx: dot.x, cy: dot.y, r: grown + 2.6, class: 'hovring' }),
        ]),
  );
}

/** The brush in `layer`, from `from` to `to` across the plot between `top` and `bottom`, in place of the one it held; none takes it away. */
export function paintBrush(layer: SVGGElement, brush: { from: number; to: number; top: number; bottom: number } | null): void {
  layer.replaceChildren(
    ...(brush === null
      ? []
      : [node('rect', { x: brush.from, y: brush.top, width: brush.to - brush.from, height: brush.bottom - brush.top, class: 'brush', 'data-testid': 'dashboard.brush' })]),
  );
}
