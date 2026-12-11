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

import { useEffect, useRef, useState } from 'react';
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
    const { env } = asked;
    const envId = env.env_id;
    let live = true;
    let ended = false;
    // Whether an answer has said the start is under way, its end then the event's; an end heard
    // before that waits for the answer.
    let underWay = false;
    let heard: PersonStart | null = null;

    const land = (next: FolderScreen | 'picked' | 'stopped') => {
      askAgain.current = null;
      endUiState(SCOPE, { env_id: envId, outcome: typeof next === 'string' ? next : next.phase });
      if (next === 'stopped') setAsked(null);
      else if (next !== 'picked') setScreen(next);
    };
    const failed = () => {
      if (live) land({ phase: 'failed', reason: null, detail: null });
    };
    const read = async () => {
      const result = await api.GET('/api/environments/{env_id}/folders', { params: { path: { env_id: envId } } });
      if (result.error) throw toApiError(result.error, result.response.status);
      if (!live) return;
      const { folders, reason, detail } = result.data;
      if (folders === null) land({ phase: 'failed', reason, detail });
      else if (folders.length === 1) {
        land('picked');
        picked.current(env, folders[0]);
      } else land({ phase: 'folders', folders });
    };
    const end = (outcome: PersonStart) => {
      if (ended) return;
      ended = true;
      askAgain.current = null;
      off();
      if (outcome.state === 'running') read().catch(failed);
      else if (outcome.status === 'stopped') land('stopped');
      else land({ phase: 'failed', reason: outcome.reason, detail: null });
    };
    const off = addEventListener(ENDED, (data) => {
      const outcome = data as PersonStart;
      if (outcome.env_id !== envId || !live) return;
      if (underWay) end(outcome);
      else heard = outcome;
    });
    const ask = () => {
      start({ path: { env_id: envId } }).then(
        (answer) => {
          if (!live) return;
          if (answer.state === 'running' || answer.state === 'failed') end(answer);
          else {
            underWay = true;
            if (heard !== null) end(heard);
          }
        },
        () => {
          if (!live || ended) return;
          ended = true;
          off();
          failed();
        },
      );
    };
    askAgain.current = ask;
    ask();
    return () => {
      live = false;
      askAgain.current = null;
      off();
    };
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
