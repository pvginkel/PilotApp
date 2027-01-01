/** The version of the tiny app's page, which looks for a newer one as the page's stream is back, and has itself loaded again for it. */

import { useEffect } from 'react';
import type { Frame } from 'pilot-core-frame';

export function useRelease(name: string, { stream, reload }: Frame): string {
  const own = document.documentElement.dataset.version!;
  useEffect(() => {
    const look = async () => {
      if (!stream.read()) return;
      const answer = await fetch(`/ui/${name}/version.json`, { cache: 'no-store' });
      if (!answer.ok) return;
      const { version } = (await answer.json()) as { version: number };
      if (String(version) !== own) reload();
    };
    return stream.onChange(() => void look());
  }, [name, own, stream, reload]);
  return own;
}
