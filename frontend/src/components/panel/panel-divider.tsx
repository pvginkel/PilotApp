/**
 * The divider between the side panel and what stands left of it, off a phone, in a project and a
 * draft alike (R12), a drag line (`useDragLine`): dragged, or moved by the arrow keys while it has
 * the focus, it sets the panel's width, which the browser keeps, every project's in pixels and every
 * draft's as a share of the window, dragging one leaving the other (F133). Whatever is kept, the
 * panel stands no narrower than `PANEL_LEAST` and leaves `BESIDE_LEAST` to its left, the timeline's
 * column, a draft's chat or the tab showing, wherever the page holds both; where it does not, below
 * 760 px off a phone, the list a drawer there, the panel stands at its least and leaves the rest. A
 * width held in for want of room stays kept as it was. It sets `--panel` on the project's page, which
 * the panel's width reads (panel.css).
 */

import { useLayoutEffect, useState } from 'react';
import { useDragLine } from '@/hooks/use-drag-line';
import { rememberPanelWidth, useBrowserState } from '@/lib/browser-state';
import { cssPx } from '@/lib/zoom';

const PANEL_LEAST = 320;
const BESIDE_LEAST = 440;

interface PanelDividerProps {
  /** The project's page, the panel's and what stands left of it, once drawn. */
  project: HTMLElement | null;
  /** The project is a draft. */
  draft: boolean;
}

export function PanelDivider({ project, draft }: PanelDividerProps) {
  const kept = useBrowserState().panelWidths;
  const [room, setRoom] = useState<{ page: number; window: number } | null>(null);

  useLayoutEffect(() => {
    if (project === null) return undefined;
    const measure = () => setRoom({ page: cssPx(project.getBoundingClientRect().width), window: cssPx(window.innerWidth) });
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(project);
    return () => observer.disconnect();
  }, [project]);

  const { width, line } = useDragLine({
    kept: room === null ? null : draft ? kept.draft * room.window : kept.project,
    least: PANEL_LEAST,
    most: room === null ? null : Math.max(PANEL_LEAST, room.page - BESIDE_LEAST),
    sizes: 'right',
    keep: (to) => rememberPanelWidth(draft ? 'draft' : 'project', draft ? to / room!.window : to),
  });

  useLayoutEffect(() => {
    if (project === null || width === null) return undefined;
    project.style.setProperty('--panel', `${width}px`);
    return () => {
      project.style.removeProperty('--panel');
    };
  }, [project, width]);

  return <div className="drag-line" aria-label="The side panel’s width" data-testid="panel.divider" {...line} />;
}
