/**
 * What the shell and a frame say to each other, over Penpal and over nothing else: the calls that each side takes
 * of the other, and what goes along with them. They stand here alone, and the shell takes them from here.
 *
 * The shell owns the address bar and the browser's history. A frame says where somebody moved in it, and hears
 * where it is to be. It hears too whether it is shown: a hidden one has no size, and nobody sees what is new in it.
 * The navigation is the shell's as well, and a frame can say where a press on an entry of its app's leads.
 *
 * The page's one stream from Core is the shell's too. A frame names the channels that it wants, and gets the events of
 * those, hidden or not. An event that comes while the stream is broken is lost, so a frame hears of that as well.
 *
 * What a frame wants of the shell's page holds while that frame is shown: the shell takes it away as the frame is
 * hidden and puts it back as it is shown again. A toast is no part of that, and a hidden frame can raise one. The shell
 * knows who is signed in, renews the sign-in, and has the theme and the size of the UI, which a frame sets on its own
 * page. One press that writes is under way at a time in all of Pilot's page, the shell's own and every frame's.
 *
 * And the shell loads a page again: an app's alone, where the app asks for that, or all of Pilot's, for a newer version
 * of its own. Either waits until it takes nothing from anybody. What is typed the shell sees by itself, and what a frame
 * is saving the frame says. Whether a phone's keyboard is up is the shell's to say too, since the window that shrinks for
 * one is the shell's.
 */

/**
 * The version of all that is said here. A change that an older side would take wrongly has the next one, by which
 * the shell tells a frame that doesn't fit it: such a one gets no answer, and the shell's page is loaded again.
 */
export const VERSION = 1;

/** What the shell takes from a frame. */
export type ShellWords = {
  /**
   * The first word of a frame, as its page starts: the version of what it says. The answer has all that it needs to
   * draw, and never comes where that version isn't the shell's. This word stays as it is in every version, since an old
   * side has to be able to say it to a new one.
   */
  connect: (version: number) => Welcome | Promise<Welcome>;
  /**
   * What the frame wants of the shell's page while it is shown, all of it each time. The first one says too that its
   * page can be seen: until then nobody sees it, and on a phone neither the navigation nor the bar of the home shows.
   */
  want: (wants: AllWants) => void;
  /** Somebody moved in the frame, which is there already: the address bar and the browser's history follow. */
  move: (move: Move) => void;
  /** Goes back or forward in the browser's history. The frame stays where it is until it hears its new place. */
  go: (step: Step) => void;
  /**
   * Somebody took a link in the frame to an address that isn't its app's: the shell goes there, to another app's
   * frame or to a page of its own. The frame stays where it is.
   */
  follow: (link: Link) => void;
  /**
   * The frame wants the events of this channel of Core's. The answer comes once Core has it, however long that takes:
   * what the app reads from then on misses nothing. A frame names a channel once, however many of its parts want it.
   */
  listen: (channel: string) => Promise<void>;
  /** It wants them no longer. */
  unlisten: (channel: string) => void;
  /**
   * Whether a call of the frame's has waited for so long that the connection counts as slow, said as that changes. It
   * counts while the frame is shown.
   */
  slow: (slow: boolean) => void;
  /** A toast for the shell to draw, whether or not the frame is shown. */
  toast: (toast: AppToast) => void;
  /** The app's toast of this name goes, where it still stands. */
  dropToast: (name: string) => void;
  /**
   * An app's backend took the sign-in for run out: the shell renews it. The answer comes once it is renewed, or is
   * false where it is over, which the shell leads to the sign-in page by itself. All who ask meanwhile share the one.
   */
  renew: () => Promise<boolean>;
  /**
   * Whether a person's press that writes is under way in the frame, said as that changes, whether or not the frame is
   * shown: until it is over another one does nothing in the shell and in every other frame.
   */
  press: (underWay: boolean) => void;
  /**
   * Whether a write is under way in the frame, one that no press made too, said as that changes: a reload that would take
   * the frame waits for its end, and no press does.
   */
  saving: (underWay: boolean) => void;
  /**
   * The app wants its page loaded again, as for a new version of its own: the shell puts a new frame in its place, at the
   * address where it is, once that takes nothing from the person.
   */
  reload: () => void;
  /**
   * The shell's own page says that it stands in an app's frame, at this address, as after a link that no router
   * took. The shell around it goes to that address, and puts the app's page back in the frame.
   */
  strayed: (href: string) => void;
};

/** What a frame takes from the shell. */
export type FrameWords = {
  /** Where the frame is to be from now on, after each move that isn't its own, a step back that it asked for among them. */
  goTo: (place: Place) => void;
  /** Whether the frame is shown from now on, or hidden. */
  show: (shown: boolean) => void;
  /** Who is signed in, as Core says it from now on. */
  person: (person: Person) => void;
  /** How the shell's page looks from now on. */
  look: (look: Look) => void;
  /** Whether a press that writes is under way elsewhere from now on, in the shell or in another frame: one in this frame does nothing then. */
  press: (elsewhere: boolean) => void;
  /** Whether a phone's keyboard is up from now on, to which a tab line of the frame's own gives way. */
  keyboard: (up: boolean) => void;
  /** Somebody pressed the shell's dimmed page, beside the frame's modal dialog, which does what it does at any such press. */
  pressedBeside: () => void;
  /**
   * Somebody in another entry pressed the one of this address, which the app has in the list of the apps. The answer
   * says where that leads. Without one the shell leads to where the person was in the entry.
   */
  wayTo: (entry: string) => Way | undefined;
  /** An event of a channel that the frame wants. */
  hear: (event: ChannelEvent) => void;
  /**
   * Whether the page's stream stands from now on, with every channel that the frame wants, or is broken. Each time it is
   * back the app reads its data again, since nothing says what it missed.
   */
  stream: (stands: boolean) => void;
};

/** The answer to a frame that connects. */
export type Welcome = {
  /** Where it is to be, which can be another place than its first address: the person may have gone on as it loaded. */
  place: Place;
  /** The index of the entry at which the shell's page was loaded. An entry under it is an earlier page's. */
  loadedAt: number;
  /** Whether it is shown. The person may have gone to another app as it loaded. */
  shown: boolean;
  person: Person;
  look: Look;
  /** Whether the page's stream stands. */
  stream: boolean;
  /** Whether a press that writes is under way elsewhere. */
  press: boolean;
  /** Whether a phone's keyboard is up. */
  keyboard: boolean;
};

/** Who is signed in, with all that Core says of a person to a page. Whoever gets as far as an app has a handle. */
export type Person = {
  handle: string | null;
  handle_prefill: string | null;
  name: string | null;
  initials: string | null;
  avatar_slot: number | null;
  alarms: boolean | null;
};

/** How the shell's page looks, which a frame's does too. */
export type Look = {
  /** The theme as it is drawn, the system's where the person has that. */
  theme: 'light' | 'dark';
  /**
   * The size of the UI as the person picked it, its step from 0. None is picked at first, and a page then takes its
   * window's own (pilot-ui's size.ts), which a frame has in common with the shell.
   */
  size: number | null;
};

/** What an app wants of the shell's page. What it says nothing of is as the shell has it. */
export type Wants = {
  /** The page's title, which a browser's tab has; without one the shell's own. */
  title?: string;
  /** Whether the navigation at a phone's foot shows, which it does where the app doesn't say. Off a phone it stands in the app bar, always. */
  navigation?: boolean;
  /** Whether a phone's page has the bar of the home at its top, with Pilot's name and the avatar. It has none where the app doesn't say. */
  homeBar?: boolean;
};

/** All that a frame wants of it. */
export type AllWants = Wants & {
  /** Whether a modal dialog of the frame's is open: the shell's page is then as dark as the frame's own under it. */
  dialog: boolean;
};

export type AppToast = {
  /** By this it takes the place of the app's last toast of the same name, and can be dropped. Another app's names are its own. */
  name?: string;
  kind: 'success' | 'error' | 'warning' | 'info';
  words: string;
  /** An error's detail, for whoever is to look into it. It is in the toast to copy, where the stage lets a page show such. */
  detail?: string;
  /** How long it stands, in milliseconds; without that as long as the shell's own do. */
  lasts?: number;
};

/** An event that an app's backend sent to a channel of Core's, for the open pages. */
export type ChannelEvent = {
  /** The channel's name, which begins with the name of the app that sent it. */
  channel: string;
  /** What happened, a word that the listener knows. */
  name: string;
  /** What there is to know of it. */
  data: unknown;
};

/**
 * What an app keeps at an entry of the browser's history, which is the state that its router gives the entry. The
 * shell never reads it, and adds nothing to it. An entry that no app has written to has an empty one.
 */
export type Note = Readonly<Record<string, unknown>>;

/** An entry of the browser's history. */
type Entry = {
  /** The path with its query and what is behind the `#`, each as it was written. */
  href: string;
  note: Note;
  /**
   * The entry's own name, by which it is known when somebody returns to it, after a reload too. Whoever writes an
   * entry names it, a frame or the shell, and one that is written anew has another.
   */
  key: string;
};

/** Where a frame is to be. */
export type Place = Entry & {
  /**
   * The number of the shell's move that led here, one more at each. A frame takes a place only where it has heard of
   * none as new, so one that has to be taken after all, as where the shell dropped a move of the frame's, has a new
   * number.
   */
  move: number;
  /** Which entry of the browser's history it is. */
  index: number;
  arrival: Arrival;
};

/**
 * How the person came to an entry, which a frame can't tell by its own page:
 *
 * - `opened`: the page was loaded at it, from a link elsewhere or an address typed into another page.
 * - `typed`: its address was typed into the page while that was open. It stays so each time the person returns to it,
 *   until something is written there or the page is loaded at it.
 * - `moved`: by a move in Pilot.
 * - `returned`: by Back or forward.
 * - `reloaded`: the page was loaded again at it, as by F5, or the app's alone for a new version of it.
 */
export type Arrival = 'opened' | 'typed' | 'moved' | 'returned' | 'reloaded';

/**
 * The newest move of the shell's that the frame had heard of as somebody moved in it. The shell drops what comes from
 * a frame that knew an older one than its last, since the person has gone on since.
 */
type Known = {
  known: number;
};

/** A move in a frame, to an address that can be the one that it has already. */
export type Move = Known &
  Entry & {
    /** Whether it adds an entry to the browser's history, or takes the place of the one that is there. */
    adds: boolean;
  };

/** So many entries forward, or back where it is less than none. */
export type Step = Known & {
  entries: number;
};

/** A link out of a frame, to an address of another app's or of the shell's. */
export type Link = Known & {
  href: string;
  /** Whether it adds an entry to the browser's history, or takes the place of the one that is there. */
  adds: boolean;
};

/**
 * Where a press on an entry leads by its app's word: to an address with a note, which adds an entry to the browser's
 * history or takes the place of the one that is there, or back. Where another app is shown the entry that is there is
 * that one's: an address adds one then, and back is no way.
 */
export type Way = { href: string; note: Note; adds: boolean } | 'back';
