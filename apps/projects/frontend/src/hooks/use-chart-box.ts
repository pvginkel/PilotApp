/**
 * What a chart of the dashboard's is drawn into (F164.1): the width of its box as it stands, and a
 * measure of text in the font the box draws in, which the chart's geometry takes in place of the
 * DOM. In a page that is hidden the box has no size, and its width is the last it had, so that the
 * chart stands as it was drawn.
 */

import { useLayoutEffect, useState, type RefObject } from 'react';
import { hasSize, SizeObserver } from 'pilot-ui';
import type { Measure } from '@/lib/dashboard/clip';

const measures = new Map<string, Measure>();

/** Text measured on a canvas in `family`, the font the chart's text is drawn in. */
function measureIn(family: string): Measure {
  let found = measures.get(family);
  if (found === undefined) {
    const context = document.createElement('canvas').getContext('2d') as CanvasRenderingContext2D;
    found = (text, size, weight) => {
      context.font = `${weight} ${size}px ${family}`;
      return context.measureText(text).width;
    };
    measures.set(family, found);
  }
  return found;
}

/** The width of what `ref` holds, 0 before it is drawn, and the font it draws text in, as they stand. */
export function useChartBox(ref: RefObject<HTMLDivElement | null>): { width: number; measure: Measure | null } {
  const [box, setBox] = useState<{ width: number; measure: Measure | null }>({ width: 0, measure: null });
  useLayoutEffect(() => {
    const element = ref.current;
    if (element === null) return;
    const measure = measureIn(getComputedStyle(element).fontFamily);
    const read = () => setBox((was) => (was.width === element.clientWidth && was.measure === measure ? was : { width: element.clientWidth, measure }));
    if (hasSize(element)) read();
    const observer = new SizeObserver(read);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return box;
}
