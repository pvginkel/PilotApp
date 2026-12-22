/**
 * The environment picker's folder step (F176.6, F176.8): a pick of an environment reads its
 * folders at once, whatever its status, and starts nothing, GET /api/environments/<env_id>/folders,
 * each an absolute path: several are the folder screen's list, and one is the pick, taken at once.
 * The environment's start is what the pick opens, New chat's (`chat-screen.tsx`).
 *
 * The screen meanwhile is loading, for as long as the read takes. A failed read is the
 * controller's title, its detail the line's tooltip; a second pick of the environment reads it
 * again.
 */

import { useEffect, useRef, useState } from 'react';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import type { FleetEnvironment } from '@/lib/fleet';
import { beginUiState, endUiState } from '@/lib/test/ui-state';

/** The test events' scope: `ready` once the screen has landed, its `outcome` in the metadata. */
const SCOPE = 'env-picker.folders';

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
  /** Opens the folder screen on the environment and reads its folders. */
  open: (env: FleetEnvironment, keyboard: boolean) => void;
  /** Back to the list. */
  back: () => void;
}

async function readFolders(envId: string) {
  const result = await api.GET('/api/environments/{env_id}/folders', { params: { path: { env_id: envId } } });
  if (result.error) throw toApiError(result.error, result.response.status);
  return result.data;
}

export function useFolderPick(onPicked: (env: FleetEnvironment, folder: string) => void): FolderPick {
  const [asked, setAsked] = useState<Asked | null>(null);
  const [screen, setScreen] = useState<FolderScreen>({ phase: 'loading' });
  const picked = useRef(onPicked);
  useEffect(() => {
    picked.current = onPicked;
  });

  useEffect(() => {
    if (asked === null) return undefined;
    const { env } = asked;
    let live = true;
    const land = (next: FolderScreen | 'picked') => {
      endUiState(SCOPE, { env_id: env.env_id, outcome: typeof next === 'string' ? next : next.phase });
      if (next !== 'picked') setScreen(next);
    };
    readFolders(env.env_id).then(
      ({ folders, reason, detail }) => {
        if (!live) return;
        if (folders === null) land({ phase: 'failed', reason, detail });
        else if (folders.length === 1) {
          land('picked');
          picked.current(env, folders[0]);
        } else land({ phase: 'folders', folders });
      },
      () => {
        if (live) land({ phase: 'failed', reason: null, detail: null });
      },
    );
    return () => {
      live = false;
    };
  }, [asked]);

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
