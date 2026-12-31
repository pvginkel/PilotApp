/**
 * An app's page in a frame of its own, which nothing takes down once it is made: out of view it is hidden, and is
 * told. What it shows is the app's alone, so nobody sees the page in it before the app has connected, whatever page
 * that is. One whose page has not connected in the time for it is another page, as the page server's error while the
 * app is away: another frame takes its place, again and again until the app answers, at the address of that moment.
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { connect, ErrorCode, PenpalError, WindowMessenger } from 'penpal';
import { pageAt, type FrameWords, type ShellWords } from 'pilot-core-frame';
import type { AppFrame, Standing } from '@/hooks/use-frames';
import { browserHistory, loadedAt } from '@/lib/address';
import { cn } from '@/lib/utils';
import { retryDelay } from '@/lib/retry-delay';

/** How long an app's page has to connect before the page says that the app doesn't answer, in milliseconds. */
const SILENT_MS = 5000;

/** How long a page may load after that before another one is asked for in its place. */
const LOADING_MS = 30_000;

/** What a frame no longer hears is no fault where the frame is gone. */
function ignoreGone(error: unknown): void {
  if (!(error instanceof PenpalError && error.code === ErrorCode.ConnectionDestroyed)) throw error;
}

interface AppFrameViewProps {
  frame: AppFrame;
  shown: boolean;
  onStanding: (standing: Standing) => void;
  /** Another frame is to take its place, and how it stands with the app then, where that is another way. */
  onAgain: (standing?: Standing) => void;
}

/** The newest of an app's frames. */
export function AppFrameView(props: AppFrameViewProps) {
  return <Attempt key={props.frame.attempt} {...props} />;
}

function Attempt({ frame: { app, place, standing, attempt }, shown, onStanding, onAgain }: AppFrameViewProps) {
  const element = useRef<HTMLIFrameElement>(null);
  const [src] = useState(() => pageAt(app, place.href));
  const [loaded, setLoaded] = useState(false);
  const now = useRef({ place, shown, onStanding, onAgain });
  useLayoutEffect(() => {
    now.current = { place, shown, onStanding, onAgain };
  });

  const words = useRef<Promise<{ show: (shown: boolean) => Promise<void> }>>(null);
  useEffect(() => {
    const methods: Pick<ShellWords, 'connect' | 'strayed'> = {
      connect: () => {
        const { place, shown, onStanding } = now.current;
        // One that is out of view is hidden before it draws, with the size that it had until then.
        flushSync(() => onStanding('open'));
        return { place, loadedAt, shown };
      },
      strayed: (href) => {
        now.current.onAgain('opening');
        browserHistory.push(href, {});
      },
    };
    const { promise, destroy } = connect<FrameWords>({ messenger: new WindowMessenger({ remoteWindow: element.current!.contentWindow! }), methods });
    words.current = promise;
    return destroy;
  }, []);
  useEffect(() => {
    words.current!.then(({ show }) => show(shown)).catch(ignoreGone);
  }, [shown]);

  useEffect(() => {
    if (standing === 'open') return undefined;
    const [wait, then] =
      standing === 'opening'
        ? [SILENT_MS, () => now.current.onStanding('silent')]
        : [loaded ? retryDelay(attempt) : LOADING_MS, () => now.current.onAgain()];
    const timer = setTimeout(then, wait);
    return () => clearTimeout(timer);
  }, [standing, loaded, attempt]);

  return (
    <iframe
      ref={element}
      src={src}
      title={app.title}
      className={cn('app-frame', standing !== 'open' && 'opening', standing === 'open' && !shown && 'away')}
      onLoad={() => setLoaded(true)}
      data-testid={`shell.frame.${app.name}`}
    />
  );
}
