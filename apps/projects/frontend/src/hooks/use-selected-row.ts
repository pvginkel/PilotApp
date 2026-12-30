/**
 * The row of the call selected (F165.6) among the rows by Call, which the main area scrolls: a call pressed
 * in the drawer has it brought into the middle where it is out of sight. While a call that was pressed stays
 * selected the rows stand where they are, whatever wraps over them as the main area takes another width: as
 * the drawer opens on the row pressed, and as its divider is dragged; and so they do, of any By, while the
 * drawer lists the items of a row, or of all, asked for among them. The browser's own anchoring, which
 * knows no row of a chart and holds nothing at the area's top, is off meanwhile. In a page that is hidden the
 * area has no size, and what came over the rows there is made up for as it is shown. A call the address names
 * moves nothing.
 */

import { useLayoutEffect, useRef, type RefObject } from 'react';
import { cssPx, hasSize, SizeObserver } from 'pilot-ui';
import { useCallShown, type CallSelection } from '@/hooks/use-call-selection';

/** What a row in sight stands clear of the main area's top by, under the headings there, and of its foot. */
const CLEAR_TOP = 60;
const CLEAR_FOOT = 30;

const mainOf = (chart: HTMLElement) => chart.closest<HTMLElement>('.dash-main')!;

/** The rows `chart` holds, with the row of `selection` marked `.sel` among them where it is `marked`; `lists`, whether the drawer lists what was asked for among them. */
export function useSelectedRow(chart: RefObject<HTMLElement | null>, selection: CallSelection | null, marked: boolean, lists: boolean): void {
  useCallShown(selection, () => {
    const row = chart.current!.querySelector('.row.sel > .bg');
    if (row === null) return;
    const main = mainOf(chart.current!);
    const [{ top, bottom }, box] = [row.getBoundingClientRect(), main.getBoundingClientRect()];
    if (cssPx(top - box.top) >= CLEAR_TOP && cssPx(box.bottom - bottom) >= CLEAR_FOOT) return;
    main.scrollTop += cssPx((top + bottom) / 2 - box.top) - main.clientHeight / 2;
  });

  const holds = lists || (marked && selection!.from !== null);
  const held = useRef(false);
  useLayoutEffect(() => {
    const main = mainOf(chart.current!);
    held.current = holds;
    main.style.overflowAnchor = holds ? 'none' : '';
    return () => {
      main.style.overflowAnchor = '';
    };
  }, [chart, holds]);
  useLayoutEffect(() => {
    const [rows, main] = [chart.current!, mainOf(chart.current!)];
    /** The height of what stands over the rows, while the main area has a size. */
    const over = () => cssPx(rows.getBoundingClientRect().top - main.getBoundingClientRect().top) + main.scrollTop;
    // None until it was measured.
    let was = hasSize(main) ? over() : null;
    const wrapping = new SizeObserver(() => {
      const now = over();
      if (held.current && was !== null) main.scrollTop += now - was;
      was = now;
    });
    for (const part of main.children) wrapping.observe(part, { judgedBy: main });
    return () => wrapping.disconnect();
  }, [chart]);
}
