/**
 * A dropped connection (F149): while the browser's connection to Pilot's server is down or slow, the whole page lies
 * under the scrim, the bar, an app's frame and a dialog included, taking every click, with a badge in its middle:
 * Lucide's loader turning before "Connecting…", or "Retrying…" once an attempt to open the stream has failed. Down is
 * the stream gone for more than DOWN_AFTER after it stood or not up DOWN_AFTER after the launch, or the browser offline;
 * slow, a call that has been under way for too long, of the page's own or of the app's that shows. It lifts at once when
 * the connection is back.
 */

import { useEffect, useState, useSyncExternalStore } from 'react';
import { LoaderCircle } from 'lucide-react';
import type { StreamState } from '@/lib/stream/page-stream';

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

export function ConnectionTint({ stream, slow }: { stream: StreamState; slow: boolean }) {
  const stands = stream === 'stands';
  const online = useSyncExternalStore(subscribeOnline, () => navigator.onLine);
  const [down, setDown] = useState(false);
  useEffect(() => {
    if (stands) return;
    const timer = setTimeout(() => setDown(true), DOWN_AFTER);
    return () => {
      clearTimeout(timer);
      setDown(false);
    };
  }, [stands]);
  if (online && !slow && (stands || !down)) return null;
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
        {stream === 'retrying' ? 'Retrying…' : 'Connecting…'}
      </span>
    </div>
  );
}
