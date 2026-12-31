/**
 * The conditions that hold all work, which the gold bar shows (F125; UC *The gold bar*), as GET
 * /api/projects/ui/conditions reads them and the server's `conditions_changed`, the same body,
 * tells them at each turn (pilot-agents-ui's use-told-read.ts).
 */

import { useToldRead } from 'pilot-agents-ui';
import { useSseContext } from '@/contexts/sse-context';
import { useGetConditions } from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

export type Condition = components['schemas']['ConditionsSchema.6c014b4']['conditions'][number];

/** The read's key, its generated hook's. */
const CONDITIONS_KEY = ['getConditions', undefined];

export function useConditions(): Condition[] {
  const query = useGetConditions();
  useToldRead(useSseContext(), CONDITIONS_KEY, 'conditions_changed');
  useUiStateInstrumentation('shell.conditions', { isLoading: query.isLoading, error: query.error });
  return query.data?.conditions ?? [];
}
