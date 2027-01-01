/**
 * Looks for a newer version of this page than the one that is open, each time its stream stands (again), since a roll of
 * Core's ends every stream: the commit that the page is built from and the one that the page server has in
 * `/version.json` are another. The page is then to be loaded again.
 */

import { useEffect } from 'react';
import { pageStream } from '@/lib/event-stream';
import { pageReload } from '@/lib/page-reload';

/** Where this page is, which the tab remembers a reload by. */
const PAGE = '/';

/** The version that the page server has now; none while it doesn't answer, which the page asks again as its stream is back. */
async function readServed(): Promise<string | null> {
  const answer = await fetch('/version.json', { cache: 'no-store' }).catch(() => null);
  return answer?.ok ? ((await answer.json()) as { version: string }).version : null;
}

async function look(): Promise<void> {
  if (pageStream.state.read() !== 'stands') return;
  const served = await readServed();
  if (served === import.meta.env.VITE_BUILD_COMMIT) pageReload.settle(PAGE);
  else if (served !== null) pageReload.owe(PAGE, served);
}

export function useNewerVersion(): void {
  useEffect(() => {
    void look();
    return pageStream.state.onChange(() => void look());
  }, []);
}
