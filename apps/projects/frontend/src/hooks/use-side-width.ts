/**
 * The width of a pane at the right of a box, off a phone, set by the drag line between it and what
 * stands left of it (`useDragLine`): the side panel's on the project's page (`PanelDivider`) and the
 * drawer's on the dashboard's (`DrawerDivider`). Whatever is kept, the pane stands no narrower than its
 * least and leaves its least to what stands left of it, wherever the box holds both; where it does not,
 * the pane stands at its least and leaves the rest. Its use says how a width is kept, in pixels or as a
 * share of the window; one held in for want of room stays kept as it was. It is set as a CSS property,
 * the width of the pane itself or one its CSS reads. In a page that is hidden the box has no size, and the
 * width stands as it was.
 */

import { useLayoutEffect, useState } from 'react';
import { cssPx, hasSize, SizeObserver } from 'pilot-ui';
import { useDragLine } from '@/hooks/use-drag-line';

interface SideWidthUse {
  /** The box that holds the pane and what stands left of it, once drawn. */
  box: HTMLElement | null;
  /** The element the width is set on, once drawn, and as which CSS property. */
  on: HTMLElement | null;
  property: string;
  /** The least the pane takes, and the least it leaves to its left. */
  least: number;
  besideLeast: number;
  /** The width kept, in a window `room` wide, and how one is kept. */
  kept: (room: number) => number;
  keep: (width: number, room: number) => void;
}

/** The line's props, `useDragLine`'s. */
export function useSideWidth({ box, on, property, least, besideLeast, kept, keep }: SideWidthUse): ReturnType<typeof useDragLine>['line'] {
  const [room, setRoom] = useState<{ box: number; window: number } | null>(null);

  useLayoutEffect(() => {
    if (box === null) return undefined;
    const measure = () => setRoom({ box: cssPx(box.getBoundingClientRect().width), window: cssPx(window.innerWidth) });
    if (hasSize(box)) measure();
    const observer = new SizeObserver(measure);
    observer.observe(box);
    return () => observer.disconnect();
  }, [box]);

  const { width, line } = useDragLine({
    kept: room === null ? null : kept(room.window),
    least,
    most: room === null ? null : Math.max(least, room.box - besideLeast),
    sizes: 'right',
    keep: (to) => keep(to, room!.window),
  });

  useLayoutEffect(() => {
    if (on === null || width === null) return undefined;
    on.style.setProperty(property, `${width}px`);
    return () => {
      on.style.removeProperty(property);
    };
  }, [on, property, width]);

  return line;
}
