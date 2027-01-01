/** A frame's connection to the shell, over Penpal. */

import type { RouterHistory } from '@tanstack/react-router';
import { connect, WindowMessenger, type Messenger } from 'penpal';
import { channelsBy, type Channels } from './channels';
import { frameHistory } from './history';
import { addressAt, type AppRoutes } from './routes';
import { signedInCalls, type SignedInCalls } from './signed-in-calls';
import { callTimes, type CallTimes } from './slow-calls';
import { told, type Told } from './told';
import { wantsBy, type AppWants } from './wants';
import { VERSION, type Arrival, type FrameWords, type Look, type Person, type ShellWords, type Wants, type Way } from './words';

/** What an app says of a press on an entry of its own, by the entry's address; nothing where it has no way of its own. */
type WayTo = (entry: string) => Way | undefined;

/** What an app in a frame has of the shell. */
export interface Frame {
  /** The history that the app gives its router. */
  history: RouterHistory;
  /** How the person came to the entry that the history is at now. */
  arrival: () => Arrival;
  /** The index of the entry at which the shell's page was loaded, as `__TSR_index` has each entry's in the history. */
  loadedAt: number;
  /** Whether the frame is shown. */
  shown: Told<boolean>;
  /** Who is signed in. */
  person: Told<Person>;
  /** The theme and the size of the UI, for pilot-ui's `startTheme` and `startSize`, by which the app's page has them too. */
  theme: Told<Look['theme']>;
  size: Told<Look['size']>;
  /** What the app wants of the shell's page while it is shown, where it wants something else than it said last. */
  want: AppWants['want'];
  /** Says that a modal dialog of the app's is open, under which the shell's page is dimmed as the app's own is. */
  dialogOpen: AppWants['dialogOpen'];
  /**
   * The presses that write in the shell and in the other apps' frames, for pilot-ui's `sharePresses`, by which one is
   * under way at a time in all of Pilot's page. A write that no press made is none of them.
   */
  presses: { elsewhere: () => boolean; tell: ShellWords['press'] };
  /**
   * Says whether a write of the app's is under way, by a press or not, each time that changes: a reload that would take
   * the page waits for its end.
   */
  saving: ShellWords['saving'];
  /**
   * Has the app's page loaded again, as for a new version of it, at the address where it is: another page takes the place
   * of this one, once nobody types and nothing that is typed or being saved would be lost. An app asks for it once for
   * each version, or its page would be loaded again and again.
   */
  reload: ShellWords['reload'];
  /** Whether a phone's keyboard is up, for the `keyboardUp` of a tab line of the app's. */
  keyboardUp: Told<boolean>;
  /** Raises a toast, which the shell draws, whether or not the frame is shown. */
  toast: ShellWords['toast'];
  /** Takes the app's toast of a name away. */
  dropToast: ShellWords['dropToast'];
  /**
   * From here on `wayTo` says where a press on an entry of the app's leads, whether or not the frame is shown; returns
   * its removal. An app that has none leaves each to the shell.
   */
  onEntry: (wayTo: WayTo) => () => void;
  /** Listens to a channel of Core's from here on, whether or not the frame is shown. */
  listen: Channels['listen'];
  /**
   * Whether the page's stream stands. An event that comes while it is broken is lost, so an app reads its data again
   * each time it is back.
   */
  stream: Told<boolean>;
  /**
   * The answer to a request to the app's backend. One that came too late for the sign-in waits until the shell has
   * renewed that, and is sent once more. An app that times it (`timed`) times that wait with it.
   */
  send: SignedInCalls['send'];
  /** The answer to a call of the app's, which has the shell show a slow connection where it takes too long. */
  timed: CallTimes['timed'];
}

/**
 * What an app does as the shell has answered, while nobody sees its page yet: it sets the theme and the size on its
 * page, and says what it wants of the shell's from the first moment on.
 */
type Begin = (frame: Frame) => Wants;

/** What the shell tells again as it changes, beside what it said in its answer. */
type News = Pick<FrameWords, 'goTo' | 'show' | 'person' | 'look' | 'stream' | 'press' | 'keyboard'>;

/** Connects the app at `address` to the shell that listens at the other end of `messenger`. */
export async function connectOver(messenger: Messenger, address: string, begin: Begin = () => ({})): Promise<Frame> {
  // The shell can go on while it answers, and says so before its answer is here. What came so is the newer, and is
  // taken after it.
  let answered!: (take: News) => void;
  const answer = new Promise<News>((resolve) => (answered = resolve));
  let wayTo: WayTo | undefined;
  const methods: FrameWords = {
    goTo: (place) => void answer.then((take) => take.goTo(place)),
    show: (shown) => void answer.then((take) => take.show(shown)),
    person: (person) => void answer.then((take) => take.person(person)),
    look: (look) => void answer.then((take) => take.look(look)),
    stream: (stands) => void answer.then((take) => take.stream(stands)),
    press: (elsewhere) => void answer.then((take) => take.press(elsewhere)),
    keyboard: (up) => void answer.then((take) => take.keyboard(up)),
    wayTo: (entry) => wayTo?.(entry),
    hear: (event) => channels.hear(event),
    pressedBeside: () => wants.pressedBeside(),
  };

  const shell = await connect<ShellWords>({ messenger, methods }).promise;
  const channels = channelsBy(
    (channel) => shell.listen(channel),
    (channel) => void shell.unlisten(channel),
  );
  const wants = wantsBy((all) => void shell.want(all));
  const welcome = await shell.connect(VERSION);
  const { history, arrival, take } = frameHistory(shell, address, welcome.place);
  const { tell: tellShown, ...shown } = told(welcome.shown);
  const { tell: tellPerson, ...person } = told(welcome.person);
  const { tell: tellTheme, ...theme } = told(welcome.look.theme);
  const { tell: tellSize, ...size } = told(welcome.look.size);
  const { tell: tellStream, ...stream } = told(welcome.stream);
  const { tell: tellPress, ...press } = told(welcome.press);
  const { tell: tellKeyboard, ...keyboardUp } = told(welcome.keyboard);
  answered({
    goTo: take,
    show: tellShown,
    person: tellPerson,
    look: ({ theme, size }) => {
      tellTheme(theme);
      tellSize(size);
    },
    stream: tellStream,
    press: tellPress,
    keyboard: tellKeyboard,
  });
  await answer;

  const { timed, slow } = callTimes();
  slow.onChange(() => void shell.slow(slow.read()));
  const { send } = signedInCalls(() => shell.renew());
  const frame: Frame = {
    history,
    arrival,
    loadedAt: welcome.loadedAt,
    shown,
    person,
    theme,
    size,
    want: wants.want,
    dialogOpen: wants.dialogOpen,
    presses: { elsewhere: press.read, tell: (underWay) => void shell.press(underWay) },
    saving: (underWay) => void shell.saving(underWay),
    reload: () => void shell.reload(),
    keyboardUp,
    toast: (toast) => void shell.toast(toast),
    dropToast: (name) => void shell.dropToast(name),
    onEntry: (said) => {
      wayTo = said;
      return () => void (wayTo = undefined);
    },
    listen: channels.listen,
    stream,
    send,
    timed,
  };
  wants.want(begin(frame));
  return frame;
}

/**
 * Connects the page to the shell in whose frame it is. An app calls it as its page starts, and draws nothing before
 * it has the answer, which is all that it needs to draw; `begin` has it first, before anybody sees the page. It waits
 * for as long as the shell takes, and without an end where the two are of versions that don't fit. A page that somebody
 * opened by itself gets none: it leads the browser to the same address under the shell.
 */
export async function connectToShell(routes: AppRoutes, begin?: Begin): Promise<Frame> {
  if (window.parent !== window) {
    const frame = await connectOver(new WindowMessenger({ remoteWindow: window.parent }), routes.address, begin);
    keepOffTheFocus(frame.shown);
    return frame;
  }
  const { pathname, search, hash } = window.location;
  window.location.replace(addressAt(routes, pathname + search + hash));
  return new Promise(() => {});
}

/**
 * A field of a page that opens out of view would take the focus, as one that has it from the start, out of the app that
 * a person works in. Nothing in the page can before it is shown.
 */
function keepOffTheFocus({ read, onChange }: Told<boolean>): void {
  if (read()) return;
  const root = document.documentElement;
  root.inert = true;
  const stop = onChange(() => {
    root.inert = false;
    stop();
  });
}
