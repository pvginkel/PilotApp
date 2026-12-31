/**
 * The harbour's messages for whoever is signed in, which its backend takes for read each time they show. That is how an
 * app clears its badge: it hears that it is shown, and tells Core by its backend.
 */

import { useEffect, useSyncExternalStore } from 'react';
import type { Frame } from 'pilot-core-frame';

export function Messages({ frame: { shown, send } }: { frame: Pick<Frame, 'shown' | 'send'> }) {
  const isShown = useSyncExternalStore(shown.onChange, shown.read);
  useEffect(() => {
    if (isShown) void send(new Request('/api/harbour/ui/messages/read', { method: 'POST' }));
  }, [isShown, send]);
  return <p>The tide turns at noon.</p>;
}
