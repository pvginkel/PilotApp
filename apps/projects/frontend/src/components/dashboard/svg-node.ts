/** The SVG elements a chart's hand-drawn nodes are made of (F164.1). */

const SVG = 'http://www.w3.org/2000/svg';

/** An SVG element with its attributes, and what it holds. */
export function node(name: string, attributes: Record<string, string | number>, ...children: (SVGElement | string)[]): SVGElement {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, String(value));
  element.append(...children);
  return element;
}

export const line = (x1: number, x2: number, y1: number, y2: number, className: string) => node('line', { x1, x2, y1, y2, class: className });
