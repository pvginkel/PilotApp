/**
 * The week's usage, which the ring and its popover show (F196), as the page's client of Agents reads it and
 * the event `usage_changed`, the same body, tells it as it moves.
 */

import { useQuery } from '@tanstack/react-query';
import type { AgentsClient, PageEvents } from './page';
import type { Usage } from './usage';
import { useToldRead } from './use-told-read';

/** The read's key. */
export const USAGE_KEY = ['agents', 'usage'];

/**
 * Hears the week's usage move. A page calls it where it lasts for as long as the page is open, and not beside the
 * ring: a phone shows its ring on the home alone, which so has the figure of now as it is back.
 */
export function useUsageTold(events: PageEvents): void {
  useToldRead(events, USAGE_KEY, 'usage_changed');
}

/** The week's usage; undefined until it is read. */
export function useUsage(agents: AgentsClient): Usage | undefined {
  return useQuery({ queryKey: USAGE_KEY, queryFn: () => agents.usage() }).data;
}
