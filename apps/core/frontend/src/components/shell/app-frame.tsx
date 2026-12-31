/**
 * An app's page in a frame of its own, which nothing takes down once it is made: out of view it is hidden, and is
 * told. It is told too where the page's own moves lead in the app, and where somebody moved in the app the address bar
 * and the browser's history follow (address.ts). What it shows is the app's alone, so nobody sees the page in it before
 * the app has connected, whatever page that is. One whose page has not connected in the time for it is another page, as
 * the page server's error while the app is away: another frame takes its place, again and again until the app answers,
 * at the address of that moment.
 *
 * In view or not, it gets the events of the channels that it asked for, and hears how the page's stream stands. What it
 * asked for goes with its page.
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { CallOptions, connect, ErrorCode, PenpalError, WindowMessenger, type RemoteProxy } from 'penpal';
import { pageAt, type FrameWords, type Listening, type ShellWords } from 'pilot-core-frame';
import type { AppFrame, AskWay, Standing } from '@/hooks/use-frames';
import { browserHistory, follow, go, loadedAt, move } from '@/lib/address';
import { pageStream } from '@/lib/event-stream';
import { retryDelay } from '@/lib/retry-delay';
import { cn } from '@/lib/utils';

/** How long an app's page has to connect before the page says that the app doesn't answer, in milliseconds. */
const SILENT_MS = 5000;

/** How long a page may load after that before another one is asked for in its place. */
const LOADING_MS = 30_000;

/** How long a person who presses an entry waits for its app to say where that leads. */
const ANSWER_MS = 1000;

/** What a frame no longer hears is no fault where the frame is gone. */
function ignoreGone(error: unknown): void {
  if (!(error instanceof PenpalError && error.code === ErrorCode.ConnectionDestroyed)) throw error;
}

/** What an app's page doesn't say, as one that is busy or gone, or of a version without the word. */
function ignoreSilence(error: unknown): undefined {
  if (!(error instanceof PenpalError)) throw error;
}

interface AppFrameViewProps {
  frame: AppFrame;
  shown: boolean;
  onOpened: (askWay: AskWay) => void;
  onLate: () => void;
  onSlow: (slow: boolean) => void;
  /** Another frame is to take its place, and how it stands with the app then, where that is another way. */
  onAgain: (standing?: Standing) => void;
}

/** The newest of an app's frames. */
export function AppFrameView(props: AppFrameViewProps) {
  return <Attempt key={props.frame.attempt} {...props} />;
}

function Attempt({ frame: { app, place, standing, attempt }, shown, onOpened, onLate, onSlow, onAgain }: AppFrameViewProps) {
  const element = useRef<HTMLIFrameElement>(null);
  const [src] = useState(() => pageAt(app, place.href));
  const [loaded, setLoaded] = useState(false);
  const now = useRef({ place, shown, onOpened, onLate, onSlow, onAgain });
  useLayoutEffect(() => {
    now.current = { place, shown, onOpened, onLate, onSlow, onAgain };
  });

  const words = useRef<Promise<RemoteProxy<FrameWords>>>(null);
  useEffect(() => {
    const channels = new Map<string, Listening>();
    const unlisten = (channel: string) => {
      channels.get(channel)?.stop();
      channels.delete(channel);
    };
    const unlistenAll = () => [...channels.keys()].forEach(unlisten);
    const streamStands = () => pageStream.state.read() === 'stands';
    const methods: ShellWords = {
      connect: () => {
        const { place, shown, onOpened } = now.current;
        // Of a page that was here before, as one that was loaded again in the frame.
        unlistenAll();
        onOpened((entry) => promise.then(({ wayTo }) => wayTo(entry, new CallOptions({ timeout: ANSWER_MS }))).catch(ignoreSilence));
        return { place, loadedAt, shown, stream: streamStands() };
      },
      move,
      go,
      follow,
      listen: (channel) => {
        const listening = pageStream.listen(channel, (event) => void promise.then(({ hear }) => hear(event)).catch(ignoreGone));
        channels.set(channel, listening);
        return listening.ready;
      },
      unlisten,
      slow: (slow) => now.current.onSlow(slow),
      strayed: (href) => {
        const { shown, onAgain } = now.current;
        onAgain('opening');
        // Where another screen shows by now, the person has gone on since.
        if (shown) browserHistory.push(href, {});
      },
    };
    const { promise, destroy } = connect<FrameWords>({ messenger: new WindowMessenger({ remoteWindow: element.current!.contentWindow! }), methods });
    words.current = promise;
    const stopTelling = pageStream.state.onChange(() => void promise.then(({ stream }) => stream(streamStands())).catch(ignoreGone));
    return () => {
      stopTelling();
      unlistenAll();
      destroy();
    };
  }, []);
  // Before the word that it is shown, so that it is at its place by then. A move of its own has no new number.
  useEffect(() => {
    words.current!.then(({ goTo }) => goTo(now.current.place)).catch(ignoreGone);
  }, [place.move]);
  useEffect(() => {
    words.current!.then(({ show }) => show(shown)).catch(ignoreGone);
  }, [shown]);

  useEffect(() => {
    if (standing === 'open') return undefined;
    const [wait, then] =
      standing === 'opening'
        ? [SILENT_MS, () => now.current.onLate()]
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
