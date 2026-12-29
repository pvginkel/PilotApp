/**
 * The week's usage, which the usage ring and its popover show (F196), as GET /api/projects/ui/usage
 * reads it and the server's `usage_changed`, the same body, tells it as it moves
 * (`use-told-read.ts`).
 */

import { useToldRead } from '@/hooks/use-told-read';
import { useGetUsage } from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

export type Usage = components['schemas']['UsageSchema.221d78e'];

const HOOK = 'getUsage';
/** The read's key, its generated hook's. */
export const USAGE_KEY = [HOOK, undefined];

/** Hears the week's usage move for as long as the app is open: a phone shows its ring on the home alone. */
export function useUsageTold(): void {
  useToldRead(HOOK, 'usage_changed');
}

/** The week's usage; undefined until it is read. */
export function useUsage(): Usage | undefined {
  const query = useGetUsage();
  useUiStateInstrumentation('shell.usage', { isLoading: query.isLoading, error: query.error });
  return query.data;
}
