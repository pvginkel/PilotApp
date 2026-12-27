/**
 * The divider between the dashboard's main area and the drawer at its right (F165.1; the mockup's
 * `divider.js`), a drag line as the side panel's is (`useSideWidth`): it sets the drawer's width, which
 * the browser keeps as a share of the window, half of it until set, one for every view tab (F133). The
 * drawer stands no narrower than `DRAWER_LEAST` and leaves `MAIN_LEAST` to the main area. The width is
 * the drawer's own and no property that what stands in it inherits, so that dragging it past a long list
 * styles none of its cells anew.
 */

import { useSideWidth } from '@/hooks/use-side-width';
import { rememberInBrowser, useBrowserState } from '@/lib/browser-state';

const DRAWER_LEAST = 360;
const MAIN_LEAST = 440;

interface DrawerDividerProps {
  /** The box that holds the main area and the drawer, and the drawer, once drawn. */
  body: HTMLElement | null;
  drawer: HTMLElement | null;
}

export function DrawerDivider({ body, drawer }: DrawerDividerProps) {
  const { drawerShare } = useBrowserState();
  const line = useSideWidth({
    box: body,
    on: drawer,
    property: 'width',
    least: DRAWER_LEAST,
    besideLeast: MAIN_LEAST,
    kept: (room) => drawerShare * room,
    keep: (to, room) => rememberInBrowser({ drawerShare: to / room }),
  });
  return <div className="drag-line" aria-label="The drawer’s width" data-testid="dashboard.drawer.divider" {...line} />;
}
