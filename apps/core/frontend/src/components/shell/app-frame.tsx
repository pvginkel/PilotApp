/**
 * An app's page in a frame of its own, which nothing takes down once it is made: out of view it is hidden, and is
 * told. It is told too where the page's own moves lead in the app, and where somebody moved in the app the address bar
 * and the browser's history follow (address.ts). What it shows is the app's alone, so nobody sees the page in it before
 * the app has connected and has taken on the theme and the size, whatever page that is, also where the app's own was
 * there and is loaded again in the frame, as by the browser's menu. One that has not in the time for it is another page,
 * as the page server's error while the app is away: another frame takes its place, again and again until the app answers,
 * at the address of that moment. A page that has come and whose files are on their way, as over a slow line, has far
 * longer.
 *
 * In view or not, it hears who is signed in and how the page looks, raises toasts, has the sign-in renewed for a call
 * of its own that came too late, gets the events of the channels that it asked for, and hears how the page's stream
 * stands, whether a press that writes is under way elsewhere (presses.ts) and whether a phone's keyboard is up
 * (keyboard.ts). What it wants of the page's own parts is kept with the frame (use-frames.ts). All that it asked for but
 * its toasts goes with its page.
 *
 * An app that asks for it, as for a new version of its own, is loaded again alone, in another frame at its place, once
 * that takes nothing from the person. One whose page says things of another version than this page takes is answered
 * nothing. It has the whole page loaded again, and where that was done for it already it counts as an app that doesn't
 * answer (page-reload.ts).
 *
 * This page looks into the app's for four things (app-frames.ts): the keys that the app has no use for (keys.ts), what
 * a reload would take, whether somebody types there, and whether a page has come at all.
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { CallOptions, connect, ErrorCode, PenpalError, WindowMessenger, type RemoteProxy } from 'penpal';
import { pageAt, VERSION, type FrameWords, type Listening, type Person, type Place, type ShellWords } from 'pilot-core-frame';
import { retryDelay } from 'pilot-core-frame/retry-delay';
import type { AppToasts } from '@/hooks/use-app-toasts';
import type { AppFrame, Frames } from '@/hooks/use-frames';
import { useOwedReload } from '@/hooks/use-owed-reload';
import { browserHistory, follow, go, loadedAt, move } from '@/lib/address';
import { signIn } from '@/lib/api/fetch-extensions';
import { hasCome, pageIn } from '@/lib/app-frames';
import { pageStream } from '@/lib/event-stream';
import { hearTypingOn, keyboardUp } from '@/lib/keyboard';
import { hearKeysOf } from '@/lib/keys';
import { LOOK } from '@/lib/look';
import { pageReload } from '@/lib/page-reload';
import { joinPresses } from '@/lib/presses';
import { reloadHold } from '@/lib/reload-hold';
import { cn } from '@/lib/utils';

/**
 * How long an app's page has until it can be seen before the page says that the app doesn't answer, in milliseconds,
 * from its start, and anew once it has loaded.
 */
const SILENT_MS = 5000;

/**
 * How long a page may load: one that has come, as over a slow line, until the page says so of it too, and each after that
 * until another one is asked for in its place.
 */
const LOADING_MS = 30_000;

/** How long a person who presses an entry waits for its app to say where that leads. */
const ANSWER_MS = 1000;

/** An app's page, once it has connected with words of the version that this one takes. */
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

function Attempt({ frame, shown, person, frames, toasts }: AppFrameViewProps) {
  const { app, standing, attempt, page: connected, reloadOwed, reloadedAt } = frame;
  // Of the place at which the app was loaded again it hears that, until somebody moves.
  const place: Place = frame.place === reloadedAt ? { ...reloadedAt, arrival: 'reloaded' } : frame.place;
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
    const endPresses = () => {
      presses.tell(false);
      presses.tellWrite(false);
    };
    const leave = ({ persisted }: PageTransitionEvent) => {
      // Its frame is taken out, or the browser keeps all of this page for Back, with the app's in it as it is.
      if (element.current === null || persisted) return;
      endPresses();
      // At once, or the browser could draw what comes before it is hidden.
      flushSync(() => {
        setLoaded(false);
        now.current.frames.left(app);
      });
    };
    let fits!: () => void;
    const fitting = new Promise<void>((resolve) => (fits = resolve));
    const methods: ShellWords = {
      connect: (version) => {
        const { place, shown, person, frames } = now.current;
        // Of a page that was here before, whose last words can have come after it.
        unlistenAll();
        endPresses();
        if (version !== VERSION) {
          frames.misfit(app, pageReload.owe(app.page, String(version)));
          return new Promise(() => {});
        }
        fits();
        pageReload.settle(app.page);
        const { contentWindow } = element.current!;
        hearKeysOf(contentWindow!);
        hearTypingOn(contentWindow!);
        contentWindow!.addEventListener('pagehide', leave);
        frames.connected(app, {
          askWay: (entry) => page.then(({ wayTo }) => wayTo(entry, new CallOptions({ timeout: ANSWER_MS }))).catch(ignoreSilence),
          pressBeside: () => tell(page, ({ pressedBeside }) => pressedBeside()),
          isSaving: presses.isSaving,
        });
        return {
          place,
          loadedAt,
          shown,
          person,
          look: LOOK.read(),
          stream: streamStands(),
          press: presses.elsewhere.read(),
          keyboard: keyboardUp.read(),
        };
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
      saving: presses.tellWrite,
      reload: () => now.current.frames.oweReload(app),
      strayed: (href) => {
        const { shown, frames } = now.current;
        frames.again(app, 'opening');
        // Where another screen shows by now, the person has gone on since.
        if (shown) browserHistory.push(href, {});
      },
    };
    const { promise, destroy } = connect<FrameWords>({ messenger: new WindowMessenger({ remoteWindow: element.current!.contentWindow! }), methods });
    const page: Page = Promise.all([promise, fitting]).then(([words]) => words);
    words.current = page;
    const stopTelling = [
      pageStream.state.onChange(() => tell(page, ({ stream }) => stream(streamStands()))),
      LOOK.onChange(() => tell(page, ({ look }) => look(LOOK.read()))),
      presses.elsewhere.onChange(() => tell(page, ({ press }) => press(presses.elsewhere.read()))),
      keyboardUp.onChange(() => tell(page, ({ keyboard }) => keyboard(keyboardUp.read()))),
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

  useOwedReload({
    of: app.name,
    isOwed: reloadOwed,
    hold: (returning) => reloadHold([pageIn(element.current)].filter((page) => page !== null), connected!.isSaving(), returning),
    reload: () => frames.reload(app),
  });

  useEffect(() => {
    if (standing === 'open') return undefined;
    const { late, again } = now.current.frames;
    let timer: ReturnType<typeof setTimeout>;
    const isLate = () => late(app);
    const look = () => {
      if (!loaded && hasCome(element.current)) timer = setTimeout(isLate, LOADING_MS - SILENT_MS);
      else isLate();
    };
    if (standing === 'opening') timer = setTimeout(look, SILENT_MS);
    else timer = setTimeout(() => again(app), loaded ? retryDelay(attempt) : LOADING_MS);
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
