/**
 * Discuss (F39): one chat per project, whichever Discuss opens it (F39.4). Discuss on an item, a
 * block, a file's overlay or a session log opens the side panel on the Chat tab, on top, the
 * thing's full link at the start of the composer's field, drawn there as a chip, a second Discuss
 * adding a second before it (F39.3); the project's head has no Discuss (F39.2). In a draft, Discuss
 * takes its definition chat in the timeline's place instead (F46.1). Either asks for the focus in
 * the composer's field. The link is among the composer's unsent words, which the browser keeps
 * (F133): a reload finds its chip where it stood.
 */

import { createContext, useContext, useSyncExternalStore } from 'react';
import { putUnsentFirst } from '@/hooks/use-unsent-text';

/** The project's composer's field, which keys its unsent words in the browser. */
export const composerField = (projectId: string): string => `chat/${projectId}`;

/** The projects whose composer's field Discuss asked the focus for, which it takes once drawn. */
let focusing: ReadonlySet<string> = new Set();
const listeners = new Set<() => void>();

function setFocusing(projectId: string, asked: boolean): void {
  const next = new Set(focusing);
  if (asked) next.add(projectId);
  else next.delete(projectId);
  focusing = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Puts `link` at the start of the project's composer's field, none putting nothing, and asks for the focus in its field. */
export function discussIn(projectId: string, link: string | null): void {
  if (link !== null) putUnsentFirst(composerField(projectId), `${link} `);
  setFocusing(projectId, true);
}

/** The composer's field took the focus Discuss asked for. */
export function focusTaken(projectId: string): void {
  setFocusing(projectId, false);
}

/** Whether Discuss asks for the focus in the project's composer's field. */
export function useDiscussFocus(projectId: string): boolean {
  return useSyncExternalStore(subscribe, () => focusing.has(projectId));
}

/** Discuss on a project's screens, which the project's route gives: the Chat tab on top, the thing's `link` in its composer. */
export const DiscussContext = createContext<((link: string) => void) | null>(null);

export function useDiscuss(): (link: string) => void {
  return useContext(DiscussContext)!;
}
