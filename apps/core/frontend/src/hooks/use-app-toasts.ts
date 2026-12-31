/**
 * The toasts that the apps raise from their frames, one that is hidden too, as the page's own are drawn. One with a name
 * takes the place of the last that its app gave that name, so that a second copying shows one toast, and the app can
 * take it away. Another app's toast of the same name is another.
 */

import { useRef } from 'react';
import type { AppToast } from 'pilot-core-frame';
import { useToast } from '@/hooks/use-toast';
import type { ListedApp } from '@/lib/apps';

export interface AppToasts {
  show: (app: ListedApp, toast: AppToast) => void;
  drop: (app: ListedApp, name: string) => void;
}

export function useAppToasts(): AppToasts {
  const { showToast, removeToast } = useToast();
  /** The page's id of the last toast of each name, by the app and that. */
  const named = useRef(new Map<string, string>());
  const drop = (app: ListedApp, name: string) => {
    const id = named.current.get(`${app.name}/${name}`);
    if (id !== undefined) removeToast(id);
  };
  return {
    show: (app, { name, kind, words, detail, lasts }) => {
      if (name !== undefined) drop(app, name);
      const id = showToast(words, kind, { diagnostics: detail, duration: lasts });
      if (name !== undefined) named.current.set(`${app.name}/${name}`, id);
    },
    drop,
  };
}
