/**
 * An app's page in a frame of its own, which nothing takes down once it is made: out of view it is hidden, and is
 * told. It is told too where the page's own moves lead in the app, and where somebody moved in the app the address bar
 * and the browser's history follow (address.ts). What it shows is the app's alone, so nobody sees the page in it before
 * the app has connected and has taken on the theme and the size, whatever page that is. One that has not in the time
 * for it is another page, as the page server's error while the app is away: another frame takes its place, again and
 * again until the app answers, at the address of that moment.
 *
 * In view or not, it hears who is signed in and how the page looks, raises toasts, has the sign-in renewed for a call
 * of its own that came too late, gets the events of the channels that it asked for, and hears how the page's stream
 * stands and whether a press that writes is under way elsewhere (presses.ts). What it wants of the page's own parts is
 * kept with the frame (use-frames.ts). All that it asked for but its toasts goes with its page.
 *
 * This page looks into the app's in one thing: it listens to its keys, for those that the app has no use for (keys.ts).
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { CallOptions, connect, ErrorCode, PenpalError, WindowMessenger, type RemoteProxy } from 'penpal';
import { pageAt, type FrameWords, type Listening, type Person, type ShellWords } from 'pilot-core-frame';
import { retryDelay } from 'pilot-core-frame/retry-delay';
import type { AppToasts } from '@/hooks/use-app-toasts';
import type { AppFrame, Frames } from '@/hooks/use-frames';
import { browserHistory, follow, go, loadedAt, move } from '@/lib/address';
import { signIn } from '@/lib/api/fetch-extensions';
import { pageStream } from '@/lib/event-stream';
import { hearKeysOf } from '@/lib/keys';
import { LOOK } from '@/lib/look';
import { joinPresses } from '@/lib/presses';
import { cn } from '@/lib/utils';

/** How long an app's page has until it can be seen before the page says that the app doesn't answer, in milliseconds. */
const SILENT_MS = 5000;

/** How long a page may load after that before another one is asked for in its place. */
const LOADING_MS = 30_000;

/** How long a person who presses an entry waits for its app to say where that leads. */
const ANSWER_MS = 1000;

/** An app's page, once it has connected. */
type Page = Promise<RemoteProxy<FrameWords>>;

/** Tells a page something once it has connected. What it no longer hears is no fault where its frame is gone. */
function tell(page: Page, say: (words: RemoteProxy<FrameWords>) => Promise<void>): void {
  page.then(say).catch((error: unknown) => {
    if (!(error instanceof PenpalError && error.code === ErrorCode.ConnectionDestroyed)) throw error;
  });
}

/** What an app's page doesn't say, as one that is busy or gone, or of a version without the word. */
function ignoreSilence(error: unknown): undefined {
  if (!(error instanceof PenpalError)) throw error;
}

interface AppFrameViewProps {
  frame: AppFrame;
  shown: boolean;
  /** Who is signed in. */
  person: Person;
  frames: Frames;
  toasts: AppToasts;
}

/** The newest of an app's frames. */
export function AppFrameView(props: AppFrameViewProps) {
  return <Attempt key={props.frame.attempt} {...props} />;
}

function Attempt({ frame: { app, place, standing, attempt }, shown, person, frames, toasts }: AppFrameViewProps) {
  const element = useRef<HTMLIFrameElement>(null);
  const [src] = useState(() => pageAt(app, place.href));
  const [loaded, setLoaded] = useState(false);
  const now = useRef({ place, shown, person, frames, toasts });
  useLayoutEffect(() => {
    now.current = { place, shown, person, frames, toasts };
  });

  const words = useRef<Page>(null);
  useEffect(() => {
    const channels = new Map<string, Listening>();
    const unlisten = (channel: string) => {
      channels.get(channel)?.stop();
      channels.delete(channel);
    };
    const unlistenAll = () => [...channels.keys()].forEach(unlisten);
    const streamStands = () => pageStream.state.read() === 'stands';
    const presses = joinPresses();
    const methods: ShellWords = {
      connect: () => {
        const { place, shown, person, frames } = now.current;
        // Of a page that was here before, as one that was loaded again in the frame.
        unlistenAll();
        presses.tell(false);
        hearKeysOf(element.current!.contentWindow!);
        frames.connected(app, {
          askWay: (entry) => page.then(({ wayTo }) => wayTo(entry, new CallOptions({ timeout: ANSWER_MS }))).catch(ignoreSilence),
          pressBeside: () => tell(page, ({ pressedBeside }) => pressedBeside()),
        });
        return { place, loadedAt, shown, person, look: LOOK.read(), stream: streamStands(), press: presses.elsewhere.read() };
      },
      want: (wants) => now.current.frames.wants(app, wants),
      move,
      go,
      follow,
      listen: (channel) => {
        const listening = pageStream.listen(channel, (event) => tell(page, ({ hear }) => hear(event)));
        channels.set(channel, listening);
        return listening.ready;
      },
      unlisten,
      slow: (slow) => now.current.frames.slow(app, slow),
      toast: (toast) => now.current.toasts.show(app, toast),
      dropToast: (name) => now.current.toasts.drop(app, name),
      renew: signIn.calls.renew,
      press: presses.tell,
      strayed: (href) => {
        const { shown, frames } = now.current;
        frames.again(app, 'opening');
        // Where another screen shows by now, the person has gone on since.
        if (shown) browserHistory.push(href, {});
      },
    };
    const { promise: page, destroy } = connect<FrameWords>({ messenger: new WindowMessenger({ remoteWindow: element.current!.contentWindow! }), methods });
    words.current = page;
    const stopTelling = [
      pageStream.state.onChange(() => tell(page, ({ stream }) => stream(streamStands()))),
      LOOK.onChange(() => tell(page, ({ look }) => look(LOOK.read()))),
      presses.elsewhere.onChange(() => tell(page, ({ press }) => press(presses.elsewhere.read()))),
    ];
    return () => {
      for (const stop of stopTelling) stop();
      unlistenAll();
      presses.leave();
      destroy();
    };
  }, [app]);
  // Before the word that it is shown, so that it is at its place by then. A move of its own has no new number.
  useEffect(() => tell(words.current!, ({ goTo }) => goTo(now.current.place)), [place.move]);
  useEffect(() => tell(words.current!, ({ show }) => show(shown)), [shown]);
  useEffect(() => tell(words.current!, (words) => words.person(person)), [person]);

  useEffect(() => {
    if (standing === 'open') return undefined;
    const { late, again } = now.current.frames;
    const [wait, then] =
      standing === 'opening' ? [SILENT_MS, () => late(app)] : [loaded ? retryDelay(attempt) : LOADING_MS, () => again(app)];
    const timer = setTimeout(then, wait);
    return () => clearTimeout(timer);
  }, [app, standing, loaded, attempt]);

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
