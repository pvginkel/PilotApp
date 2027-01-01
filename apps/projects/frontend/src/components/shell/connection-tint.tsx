/**
 * A dropped connection (F149): while the browser's connection to Pilot's server is down,
 * the whole page lies under the scrim, a dialog included, taking
 * every click, with a badge in its middle: Lucide's loader turning before "Connecting…", or
 * "Retrying…" once an attempt to open the stream has failed. Down is the live stream gone for
 * more than DOWN_AFTER after it stood or not up DOWN_AFTER after the launch, or the browser
 * offline. It lifts at once when the connection is back, and the stream's return reads everything
 * again (`use-project-events.ts`). The stream retries for as long as it takes
 * (`sse-context-provider.tsx`). That a request of the page's is slow is the shell's to show
 * (`fetch-extensions.ts`).
 */

import { useEffect, useState, useSyncExternalStore } from 'react';
import { LoaderCircle } from 'lucide-react';
import { useSseContext } from '@/contexts/sse-context';

/** How long the stream is down before the page says so, in milliseconds. */
const DOWN_AFTER = 3000;

function subscribeOnline(listener: () => void): () => void {
  window.addEventListener('online', listener);
  window.addEventListener('offline', listener);
  return () => {
    window.removeEventListener('online', listener);
    window.removeEventListener('offline', listener);
  };
}

export function ConnectionTint() {
  const { isConnected, retrying } = useSseContext();
  const online = useSyncExternalStore(subscribeOnline, () => navigator.onLine);
  const [down, setDown] = useState(false);
  useEffect(() => {
    if (isConnected) return;
    const timer = setTimeout(() => setDown(true), DOWN_AFTER);
    return () => {
      clearTimeout(timer);
      setDown(false);
    };
  }, [isConnected]);
  if (online && (isConnected || !down)) return null;
  return <Tint retrying={retrying} />;
}

/** The scrim over the page and its badge; `retrying` once an attempt to open the stream has failed. */
export function Tint({ retrying }: { retrying: boolean }) {
  return (
    <div
      className="link-down"
      // An open dialog or menu closes on a press that reaches the document (Radix's dismissable
      // layer, pilot-ui's use-dismiss.ts).
      onPointerDown={(event) => event.stopPropagation()}
      data-testid="shell.connection"
    >
      <span className="link-badge" role="status" data-testid="shell.connection.badge">
        <LoaderCircle className="icon animate-spin" aria-hidden="true" />
        {retrying ? 'Retrying…' : 'Connecting…'}
      </span>
    </div>
  );
}
