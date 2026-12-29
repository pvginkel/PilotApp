/**
 * This page of Pilot in front of its person (F147; DB 312): its beat says its person is online,
 * and the project it shows.
 *
 * A page at any of a project's addresses shows it, by its id (`use-project-address.ts`), while the
 * Projects screen shows: behind the dashboard it shows none (F160.5).
 *
 * The page beats every thirty seconds while it is visible and has had a key, a pointer, a touch or
 * a scroll in the last two minutes, and at once when the project it shows changes. Hidden, or two
 * minutes without input, it sends its away, by beacon, so that it gets out as the page hides; the
 * server's ninety seconds end a page whose away is lost. Only a person with a handle beats: the
 * server refuses a page before it. By its beats a page in use renews its sign-in ahead of the end
 * (`sign-in.ts`). Its ui state, `shell.app-page`, is ready once the page hears its person's input.
 */

import { useEffect, useRef } from 'react';
import { useProjectOnScreen } from '@/hooks/use-project-address';
import { isPerson, type Self } from '@/hooks/use-self';
import { signIn } from '@/lib/api/fetch-extensions';
import { api } from '@/lib/api/generated/client';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

const BEAT_MS = 30_000;
const IDLE_MS = 120_000;

/**
 * A key, a pointer, a touch or a scroll, heard in the capture phase. A person's scroll comes as a
 * wheel, a touch or a key: the `scroll` event fires for the app's own scrolling too.
 */
const INPUTS = ['keydown', 'pointerdown', 'pointermove', 'touchstart', 'wheel'] as const;

function visible(): boolean {
  return document.visibilityState === 'visible';
}

/** What the page tells the server, and its own sign-in. */
interface Sends {
  /** The page is in use, at each of its beats. */
  inUse: () => void;
  /** Its first beat, showing `project`: the id the server mints it, null where it was refused. */
  open: (project: string | null) => Promise<string | null>;
  /** A later beat of the page `id`; whether the server has the page still. */
  beat: (id: string, project: string | null) => Promise<boolean>;
  /** The away of the page `id`, out before the call returns. */
  away: (id: string) => void;
}

const SENDS: Sends = {
  inUse: () => signIn.inUse(),
  open: async (project) => {
    const { data } = await api.POST('/api/projects/ui/people/self/app-pages', { body: { project_id: project } });
    return data?.id ?? null;
  },
  beat: async (id, project) => {
    const { response } = await api.PUT('/api/projects/ui/people/self/app-pages/{page_id}', { params: { path: { page_id: id } }, body: { project_id: project } });
    return response.status !== 404;
  },
  away: (id) => {
    navigator.sendBeacon(`/api/projects/ui/people/self/app-pages/${id}/away`);
  },
};

/** The page's beat and its away, while it is mounted for a person with a handle. */
class AppPage {
  /** The page's id, minted by its first beat; none before it and after its away. */
  private id: string | null = null;
  private active = false;
  private lastInput = -Infinity;
  private beatTimer: number | undefined;
  private idleTimer: number | undefined;
  /** A beat in flight, and another asked for while it is. */
  private syncing = false;
  private again = false;

  private project: string | null;
  private readonly sends: Sends;

  constructor(project: string | null, sends: Sends) {
    this.project = project;
    this.sends = sends;
  }

  start(): void {
    for (const type of INPUTS) window.addEventListener(type, this.input, { capture: true, passive: true });
    document.addEventListener('visibilitychange', this.visibility);
  }

  stop(): void {
    for (const type of INPUTS) window.removeEventListener(type, this.input, { capture: true });
    document.removeEventListener('visibilitychange', this.visibility);
    this.goAway();
  }

  show(project: string | null): void {
    if (project === this.project) return;
    this.project = project;
    if (this.active) void this.sync();
  }

  private input = (): void => {
    this.lastInput = performance.now();
    if (visible()) this.goActive();
  };

  private visibility = (): void => {
    if (!visible()) this.goAway();
    else if (performance.now() - this.lastInput < IDLE_MS) this.goActive();
  };

  private goActive(): void {
    if (this.active) return;
    this.active = true;
    this.beatTimer = window.setInterval(() => void this.sync(), BEAT_MS);
    this.armIdle(IDLE_MS - (performance.now() - this.lastInput));
    void this.sync();
  }

  private armIdle(delay: number): void {
    this.idleTimer = window.setTimeout(() => {
      const idle = performance.now() - this.lastInput;
      if (idle >= IDLE_MS) this.goAway();
      else this.armIdle(IDLE_MS - idle);
    }, delay);
  }

  private goAway(): void {
    if (!this.active) return;
    this.active = false;
    window.clearInterval(this.beatTimer);
    window.clearTimeout(this.idleTimer);
    void this.sync();
  }

  /**
   * Brings the server to the page: a beat while active, else the away of the page it has. The away
   * goes before the first await, so that it gets out inside the event that hid the page.
   */
  private async sync(): Promise<void> {
    if (this.syncing) {
      this.again = true;
      return;
    }
    this.syncing = true;
    try {
      do {
        this.again = false;
        if (this.active) await this.beat();
        else if (this.id !== null) {
          this.sends.away(this.id);
          this.id = null;
        }
      } while (this.again);
    } finally {
      this.syncing = false;
    }
  }

  /** A beat; a page the server has ended, by its away or its ninety seconds, beats afresh. */
  private async beat(): Promise<void> {
    const { project } = this;
    this.sends.inUse();
    try {
      if (this.id !== null && (await this.sends.beat(this.id, project))) return;
      this.id = await this.sends.open(project);
    } catch (error) {
      // A beat the network lost is a beat missed: the next goes at its time.
      if (!(error instanceof TypeError)) throw error;
    }
  }
}

/** This page's beat in front of `self`, under the shell, the project at its address shown while `projectsShown`. */
export function useAppPage(self: Self | undefined, projectsShown: boolean): void {
  useBeat(self, useProjectOnScreen() ?? null, projectsShown, SENDS);
}

/**
 * The beat of a page in front of `self`, by `sends`: none before they have a handle. It shows the
 * project `atAddress` while `projectsShown`.
 */
export function useBeat(self: Self | undefined, atAddress: string | null, projectsShown: boolean, sends: Sends): void {
  const projectId = projectsShown ? atAddress : null;
  const person = self !== undefined && isPerson(self);
  const shown = useRef<string | null>(null);
  const page = useRef<AppPage | null>(null);

  useEffect(() => {
    shown.current = projectId;
    page.current?.show(projectId);
  }, [projectId]);

  useEffect(() => {
    if (!person) return;
    const beating = new AppPage(shown.current, sends);
    page.current = beating;
    beating.start();
    return () => {
      beating.stop();
      page.current = null;
    };
  }, [person, sends]);
  useUiStateInstrumentation('shell.app-page', { isLoading: !person });
}
