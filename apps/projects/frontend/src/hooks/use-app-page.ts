/**
 * This page of Pilot in front of its person (F147; DB 312): its beat says its person is online,
 * and the project it shows.
 *
 * A page at any of a project's addresses shows it, by its id (`use-project-address.ts`), while the
 * Projects screen shows: behind the dashboard it shows none (F160.5).
 *
 * The page beats every thirty seconds while it is in view (`page-in-view.ts`) and has had a key, a
 * pointer, a touch or a scroll in the last two minutes, and at once when the project it shows changes.
 * Hidden, its tab or its frame alone, or two minutes without input, it sends its away, by beacon, so
 * that it gets out as the page hides; the server's ninety seconds end a page whose away is lost. Its
 * ui state, `shell.app-page`, is ready once the page hears its person's input.
 */

import { useEffect, useRef } from 'react';
import type { Told } from 'pilot-core-frame';
import { useProjectOnScreen } from '@/hooks/use-project-address';
import { api } from '@/lib/api/generated/client';
import { PAGE_IN_VIEW } from '@/lib/page-in-view';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

const BEAT_MS = 30_000;
const IDLE_MS = 120_000;

/**
 * A key, a pointer, a touch or a scroll, heard in the capture phase. A person's scroll comes as a
 * wheel, a touch or a key: the `scroll` event fires for the app's own scrolling too.
 */
const INPUTS = ['keydown', 'pointerdown', 'pointermove', 'touchstart', 'wheel'] as const;

/** What the page tells the server. */
interface Sends {
  /** Its first beat, showing `project`: the id the server mints it, null where it was refused. */
  open: (project: string | null) => Promise<string | null>;
  /** A later beat of the page `id`; whether the server has the page still. */
  beat: (id: string, project: string | null) => Promise<boolean>;
  /** The away of the page `id`, out before the call returns. */
  away: (id: string) => void;
}

const SENDS: Sends = {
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

/** The page's beat and its away, while it is mounted. */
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
  /** Ends the hearing of whether the page is in view. */
  private unwatch: (() => void) | undefined;

  private project: string | null;
  private readonly inView: Told<boolean>;
  private readonly sends: Sends;

  constructor(project: string | null, inView: Told<boolean>, sends: Sends) {
    this.project = project;
    this.inView = inView;
    this.sends = sends;
  }

  start(): void {
    for (const type of INPUTS) window.addEventListener(type, this.input, { capture: true, passive: true });
    this.unwatch = this.inView.onChange(this.visibility);
  }

  stop(): void {
    for (const type of INPUTS) window.removeEventListener(type, this.input, { capture: true });
    this.unwatch?.();
    this.goAway();
  }

  show(project: string | null): void {
    if (project === this.project) return;
    this.project = project;
    if (this.active) void this.sync();
  }

  private input = (): void => {
    this.lastInput = performance.now();
    if (this.inView.read()) this.goActive();
  };

  private visibility = (): void => {
    if (!this.inView.read()) this.goAway();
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
    try {
      if (this.id !== null && (await this.sends.beat(this.id, project))) return;
      this.id = await this.sends.open(project);
    } catch (error) {
      // A beat the network lost is a beat missed: the next goes at its time.
      if (!(error instanceof TypeError)) throw error;
    }
  }
}

/** This page's beat, the project at its address shown while `projectsShown`. */
export function useAppPage(projectsShown: boolean): void {
  useBeat(useProjectOnScreen() ?? null, projectsShown, PAGE_IN_VIEW, SENDS);
}

/** The beat of a page, by `sends`, while it is `inView`. It shows the project `atAddress` while `projectsShown`. */
export function useBeat(atAddress: string | null, projectsShown: boolean, inView: Told<boolean>, sends: Sends): void {
  const projectId = projectsShown ? atAddress : null;
  const shown = useRef<string | null>(null);
  const page = useRef<AppPage | null>(null);

  useEffect(() => {
    shown.current = projectId;
    page.current?.show(projectId);
  }, [projectId]);

  useEffect(() => {
    const beating = new AppPage(shown.current, inView, sends);
    page.current = beating;
    beating.start();
    return () => {
      beating.stop();
      page.current = null;
    };
  }, [inView, sends]);
  useUiStateInstrumentation('shell.app-page', { isLoading: false });
}
