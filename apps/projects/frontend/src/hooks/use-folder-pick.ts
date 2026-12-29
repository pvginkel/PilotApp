/**
 * The environment picker's folder step (F176.6, F176.8): a pick of an environment reads its
 * folders at once, whatever its status, and starts nothing, each an absolute path: several are the
 * folder screen's list, and one is the pick, taken at once. The environment's start is what the pick
 * opens, New chat's (`chat-screen.tsx`).
 *
 * The screen meanwhile is loading, for as long as the read takes. A failed read is the
 * controller's title, its detail the line's tooltip; a second pick of the environment reads it
 * again. The step takes the read as a call, `readFolders` the picker's: GET
 * /api/projects/ui/environments/<env_id>/folders.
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

/** What a read of an environment's folders answers: the folders, each an absolute path; or the failure's reason and tooltip, none for "Failed" alone. */
export type FoldersRead = { folders: string[] } | { reason: string | null; detail: string | null };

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

/** Reads the environment's folders from the server. */
export async function readFolders(env: FleetEnvironment): Promise<FoldersRead> {
  const result = await api.GET('/api/projects/ui/environments/{env_id}/folders', { params: { path: { env_id: env.env_id } } });
  if (result.error) throw toApiError(result.error, result.response.status);
  const { folders, reason, detail } = result.data;
  return folders === null ? { reason, detail } : { folders };
}

/** The folder step on `read`, asked once at each pick of an environment; one refused is "Failed" alone. */
export function useFolderPick(read: (env: FleetEnvironment) => Promise<FoldersRead>, onPicked: (env: FleetEnvironment, folder: string) => void): FolderPick {
  const [asked, setAsked] = useState<Asked | null>(null);
  const [screen, setScreen] = useState<FolderScreen>({ phase: 'loading' });
  const reads = useRef(read);
  const picked = useRef(onPicked);
  useEffect(() => {
    reads.current = read;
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
    reads.current(env).then(
      (answer) => {
        if (!live) return;
        if (!('folders' in answer)) land({ phase: 'failed', ...answer });
        else if (answer.folders.length === 1) {
          land('picked');
          picked.current(env, answer.folders[0]);
        } else land({ phase: 'folders', folders: answer.folders });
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
