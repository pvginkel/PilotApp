/**
 * The catalogue's parts a view is worded from (`describe.ts`), each read once in the page: the
 * dashboard's screen reads them for the tab at hand, its view or the new tab's panel, and hands them
 * down, `words`, to all that draws of it.
 */

import { useQuery } from '@tanstack/react-query';
import type { Words } from '@/lib/dashboard/describe';
import { catalogueQuery } from '@/lib/dashboard/queries';

export function useViewWords(): Words {
  return {
    dimensions: useQuery(catalogueQuery('dimensions')).data,
    measures: useQuery(catalogueQuery('measures')).data,
    time: useQuery(catalogueQuery('time')).data,
  };
}

/**
 * Reads again each part of the catalogue whose read was refused, as what calls it comes to be drawn;
 * nothing for one that has come. What opens within the view, a pane, a list, a chart, calls it.
 */
export function useWordsAgain(): void {
  useViewWords();
}

/** The same of the dimensions alone, for a list of them. */
export function useDimensionsAgain(): void {
  useQuery({ ...catalogueQuery('dimensions'), notifyOnChangeProps: [] });
}
