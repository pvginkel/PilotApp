/**
 * The divider between the side panel and what stands left of it, off a phone, in a project and a
 * draft alike (R12), a drag line (`useDragLine`): dragged, or moved by the arrow keys while it has
 * the focus, it sets the panel's width, which the browser keeps, every project's in pixels and every
 * draft's as a share of the window, dragging one leaving the other (F133). Whatever is kept, the
 * panel stands no narrower than `PANEL_LEAST` and leaves `BESIDE_LEAST` to its left, the timeline's
 * column, a draft's chat or the tab showing, wherever the page holds both; where it does not, below
 * 760 px off a phone, the list a drawer there, the panel stands at its least and leaves the rest. A
 * width held in for want of room stays kept as it was (`useSideWidth`). It sets `--panel` on the
 * project's page, which the panel's width reads (panel.css).
 */

import { useSideWidth } from '@/hooks/use-side-width';
import { rememberPanelWidth, useBrowserState } from '@/lib/browser-state';

const PANEL_LEAST = 320;
const BESIDE_LEAST = 440;

interface PanelDividerProps {
  /** The project's page, the panel's and what stands left of it, once drawn. */
  project: HTMLElement | null;
  /** The project is a draft. */
  draft: boolean;
}

export function PanelDivider({ project, draft }: PanelDividerProps) {
  const widths = useBrowserState().panelWidths;
  const line = useSideWidth({
    box: project,
    on: project,
    property: '--panel',
    least: PANEL_LEAST,
    besideLeast: BESIDE_LEAST,
    kept: (room) => (draft ? widths.draft * room : widths.project),
    keep: (to, room) => rememberPanelWidth(draft ? 'draft' : 'project', draft ? to / room : to),
  });
  return <div className="drag-line" aria-label="The side panel’s width" data-testid="panel.divider" {...line} />;
}
