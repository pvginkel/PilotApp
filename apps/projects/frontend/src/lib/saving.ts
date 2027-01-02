/** Whether a write of the page's is under way, by a press or by none, which holds back a reload that would take the page. */

import { told } from 'pilot-core-frame';
import { queryClient } from '@/lib/query-client';

/** Has `say` told it from here on, each time that it changes. */
export function startSaving(say: (underWay: boolean) => void): void {
  const { tell, onChange, read } = told(false);
  onChange(() => say(read()));
  queryClient.getMutationCache().subscribe(() => tell(queryClient.isMutating() > 0));
}
