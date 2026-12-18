/**
 * The environment picker's folder step (F176.6 to F176.8): a pick of an environment is Pilot's
 * start for a person (F183.1), which stamps its use whether it runs or not (decision 95, "Every pick
 * counts"), POST /api/environments/<env_id>/start. The route answers once KubeCoder has accepted the
 * start, at once for one found running, and the start's end, `running` or `failed`, comes as
 * `environment_start_ended` to every person's connections, listened for before the ask, since it may
 * come before the answer. Once the environment runs its folders are read,
 * GET /api/environments/<env_id>/folders, each an absolute path: several are the folder screen's
 * list, and one is the pick, taken at once.
 *
 * The screen meanwhile is loading, for as long as it takes. A start that failed is its reason, the
 * controller's, and one stopped meanwhile takes the screen back to the list; a failed read is the
 * controller's title, its detail the line's tooltip. A second pick of the same environment asks
 * again, which joins the start under way; the start carries on when the screen is left. A stream
 * that comes up again while the screen waits on the end asks again too, the end it may have missed
 * coming then as the answer or as an event.
 */

import { useEffect, useRef, useState, type RefObject } from 'react';
import type { SseContextValue } from '@/contexts/sse-context-base';
import { useSseContext } from '@/contexts/sse-context';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import { usePostEnvironmentsStartByEnvId, type PersonStartSchema_ccd2dc9 } from '@/lib/api/generated/hooks';
import type { FleetEnvironment } from '@/lib/fleet';
import { beginUiState, endUiState } from '@/lib/test/ui-state';

/** The server's event of a start's end, the route's answer's shape. */
const ENDED = 'environment_start_ended';
/** The test events' scope: `ready` once the screen has landed, its `outcome` in the metadata. */
const SCOPE = 'env-picker.folders';

type PersonStart = PersonStartSchema_ccd2dc9;
type Start = ReturnType<typeof usePostEnvironmentsStartByEnvId>['mutateAsync'];
type Listen = SseContextValue['addEventListener'];

/** The folder screen: loading, its folders, or its failure's reason and tooltip, none for "Failed" alone. */
type FolderScreen =
  | { phase: 'loading' }
  | { phase: 'folders'; folders: string[] }
  | { phase: 'failed'; reason: string | null; detail: string | null };

interface Asked {
  env: FleetEnvironment;
  /** Picked by Enter: the first folder highlighted once they show. */
  keyboard: boolean;
}

interface FolderPick {
  /** The environment whose folders the screen asks for; null on the list. */
  asked: Asked | null;
  screen: FolderScreen;
  /** Opens the folder screen on the environment and starts it. */
  open: (env: FleetEnvironment, keyboard: boolean) => void;
  /** Back to the list; the start carries on. */
  back: () => void;
}

/** What an ask lands the hook's screen with. */
interface Landing {
  setAsked: (asked: Asked | null) => void;
  setScreen: (screen: FolderScreen) => void;
  /** The hook's caller, given the one folder there is. */
  picked: RefObject<(env: FleetEnvironment, folder: string) => void>;
  /** Asks again while the screen waits on a start's end; null otherwise. */
  askAgain: RefObject<(() => void) | null>;
}

/**
 * One pick's ask: the start, its end as the answer or the event gives it, the folders read once the
 * environment runs, and the screen landed, all for as long as the screen waits on it.
 */
class FolderAsk {
  private readonly env: FleetEnvironment;
  private readonly envId: string;
  private readonly start: Start;
  private readonly landing: Landing;
  private readonly off: () => void;
  private live = true;
  private ended = false;
  // Whether an answer has said the start is under way, its end then the event's; an end heard
  // before that waits for the answer.
  private underWay = false;
  private heard: PersonStart | null = null;

  constructor(env: FleetEnvironment, start: Start, addEventListener: Listen, landing: Landing) {
    this.env = env;
    this.envId = env.env_id;
    this.start = start;
    this.landing = landing;
    this.off = addEventListener(ENDED, (data) => this.hear(data as PersonStart));
  }

  private land(next: FolderScreen | 'picked' | 'stopped'): void {
    this.landing.askAgain.current = null;
    endUiState(SCOPE, { env_id: this.envId, outcome: typeof next === 'string' ? next : next.phase });
    if (next === 'stopped') this.landing.setAsked(null);
    else if (next !== 'picked') this.landing.setScreen(next);
  }

  private failed(): void {
    if (this.live) this.land({ phase: 'failed', reason: null, detail: null });
  }

  private async read(): Promise<void> {
    const result = await api.GET('/api/environments/{env_id}/folders', { params: { path: { env_id: this.envId } } });
    if (result.error) throw toApiError(result.error, result.response.status);
    if (!this.live) return;
    const { folders, reason, detail } = result.data;
    if (folders === null) this.land({ phase: 'failed', reason, detail });
    else if (folders.length === 1) {
      this.land('picked');
      this.landing.picked.current(this.env, folders[0]);
    } else this.land({ phase: 'folders', folders });
  }

  private end(outcome: PersonStart): void {
    if (this.ended) return;
    this.ended = true;
    this.landing.askAgain.current = null;
    this.off();
    if (outcome.state === 'running') this.read().catch(() => this.failed());
    else if (outcome.status === 'stopped') this.land('stopped');
    else this.land({ phase: 'failed', reason: outcome.reason, detail: null });
  }

  private hear(outcome: PersonStart): void {
    if (outcome.env_id !== this.envId || !this.live) return;
    if (this.underWay) this.end(outcome);
    else this.heard = outcome;
  }

  ask(): void {
    this.start({ path: { env_id: this.envId } }).then(
      (answer) => {
        if (!this.live) return;
        if (answer.state === 'running' || answer.state === 'failed') this.end(answer);
        else {
          this.underWay = true;
          if (this.heard !== null) this.end(this.heard);
        }
      },
      () => {
        if (!this.live || this.ended) return;
        this.ended = true;
        this.off();
        this.failed();
      },
    );
  }

  stop(): void {
    this.live = false;
    this.landing.askAgain.current = null;
    this.off();
  }
}

export function useFolderPick(onPicked: (env: FleetEnvironment, folder: string) => void): FolderPick {
  const { isConnected, addEventListener } = useSseContext();
  const { mutateAsync: start } = usePostEnvironmentsStartByEnvId();
  const [asked, setAsked] = useState<Asked | null>(null);
  const [screen, setScreen] = useState<FolderScreen>({ phase: 'loading' });
  const picked = useRef(onPicked);
  // Asks again while the screen waits on a start's end; null otherwise.
  const askAgain = useRef<(() => void) | null>(null);
  useEffect(() => {
    picked.current = onPicked;
  });

  useEffect(() => {
    if (asked === null) return undefined;
    const asking = new FolderAsk(asked.env, start, addEventListener, { setAsked, setScreen, picked, askAgain });
    askAgain.current = () => asking.ask();
    asking.ask();
    return () => asking.stop();
  }, [asked, addEventListener, start]);

  // A stream that came up again may have missed the end.
  useEffect(() => {
    if (isConnected) askAgain.current?.();
  }, [isConnected]);

  return {
    asked,
    screen,
    open: (env, keyboard) => {
      beginUiState(SCOPE);
      setScreen({ phase: 'loading' });
      setAsked({ env, keyboard });
    },
    back: () => setAsked(null),
  };
}
