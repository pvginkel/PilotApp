/**
 * A view tab's name and icon (F161.2): on the panel "New view"; its saved view's name, as the views
 * are read now; else its drill's last level, its value's label; else its By's label. The icon is by
 * what the view presents. Pure, with no DOM: the tab's state is as the caller read it, and a value's
 * label is the caller's (`use-value-labels.ts`).
 */

import type { KeptViewTab } from '@/lib/browser-state';
import { dimensionLabel } from './describe';
import type { Catalogue, SavedView } from './queries';
import { levelNamed, type LabelOf, type Named } from './scope';
import type { ViewState } from './state';

export interface TabFace {
  name: string;
  icon: ViewState['presentation'] | 'panel';
}

/** What a tab's name is found in: the catalogue's dimensions and the views saved, either none until read, and the values' labels. */
interface FaceWords {
  dimensions: Catalogue | undefined;
  views: readonly SavedView[] | undefined;
  label: LabelOf;
}

/** The last level of the drill of `state`; none with no state, and with no drill. */
export const lastLevel = (state: ViewState | null): Named | null => (state === null || state.levels.length === 0 ? null : levelNamed(state, state.levels.length - 1));

/** The face of `tab`, at `state`; its state is none on the panel, and where the page does not read what the tab holds. */
export function faceOf(tab: KeptViewTab, state: ViewState | null, { dimensions, views, label }: FaceWords): TabFace {
  if (tab.now === null) return { name: 'New view', icon: 'panel' };
  const last = lastLevel(state);
  const view = tab.view === null ? null : (views?.find((each) => each.id === tab.view!.id)?.name ?? tab.view.name);
  const shows = state === null ? 'View' : last !== null ? label(last.dimension, last.value) : dimensionLabel(dimensions, state.by);
  return { name: view ?? shows, icon: state?.presentation ?? 'rows' };
}
