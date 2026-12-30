/**
 * What a person opened in a conversation the reader shows (F165.5): the page's, held for each tab's
 * conversation by itself, so that a tab come back to, or the conversation opened again, finds open what was
 * left open, at the height its scroll was kept with; a reload folds all of it. A text whose rest the server
 * holds back is asked for as it opens (F154.7), or as it is found open. And whether a text is long, which
 * for one of few lines is a matter of how they wrap, so of the drawer's width, and stays as it was in a page
 * that is hidden.
 */

import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { SizeObserver } from 'pilot-ui';
import { foldHeight, type FoldKind } from '@/lib/dashboard/reader-folds';
import type { Place } from '@/lib/dashboard/reader-texts';

/** What the texts of the conversation read, and what is under one, need of the reader. */
interface ReaderOpened {
  /** The keys of the texts that stand open. */
  opened: Set<string>;
  /** Asks the block at a place whole; the same function for as long as the reader is open. */
  ask: (place: Place) => void;
  /** Whether the texts the server cut come by themselves, all of them in one answer; else each as it opens. */
  follow: boolean;
  /** What stands under an opened text whose rest is yet to come. */
  waits: string;
}

export const ReaderOpenedContext = createContext<ReaderOpened | null>(null);

const held = new Map<string, Set<string>>();

/** What stands open in `conversation` as the tab `tab` reads it. */
export function openedIn(tab: string, conversation: string): Set<string> {
  const key = `${tab} ${conversation}`;
  const opened = held.get(key) ?? new Set();
  held.set(key, opened);
  return opened;
}

/** Whether the text `key` stands open, and the turning of it; `cut`, the block whose rest is yet to come, none where it is whole. */
export function useOpened(key: string, cut: Place | null): { open: boolean; turn: (open: boolean) => void } {
  const { opened, ask } = useContext(ReaderOpenedContext)!;
  const [open, setOpen] = useState(() => opened.has(key));
  useEffect(() => {
    if (open && cut !== null) ask(cut);
  }, [open, cut, ask]);
  const turn = (to: boolean) => {
    if (to) opened.add(key);
    else opened.delete(key);
    setOpen(to);
  };
  return { open, turn };
}

/** What each text measured does with its height, one observer for all of them: a conversation has thousands, and their first heights come together. */
const measured = new WeakMap<Element, (height: number) => void>();
const heights = new SizeObserver((entries) => entries.forEach(({ target, contentRect }) => measured.get(target)!(contentRect.height)));

/** Whether what `ref` holds stands higher than `fold`, a height in pixels, at whatever width it has; never where either is none. */
function usePast(ref: RefObject<HTMLElement | null>, fold: number | null): boolean {
  const [past, setPast] = useState(false);
  useLayoutEffect(() => {
    const element = ref.current;
    if (fold === null || element === null) return undefined;
    measured.set(element, (height) => setPast(height > fold + 2));
    heights.observe(element);
    return () => heights.unobserve(element);
  }, [ref, fold]);
  return past && fold !== null;
}

export interface TextFold {
  /** It is more than it shows folded. */
  long: boolean;
  open: boolean;
  turn: (open: boolean) => void;
  /** What stands in its first lines, which the page measures. */
  first: RefObject<HTMLDivElement | null>;
}

/** The fold of the text `key`, of the kind `kind`, or none that has no height it folds at; `cut`, the block whose rest is yet to come, and `more`, whether it has lines past its first. */
export function useTextFold(key: string, kind: FoldKind | null, cut: Place | null, more: boolean): TextFold {
  const { open, turn } = useOpened(key, cut);
  const first = useRef<HTMLDivElement>(null);
  const long = more || cut !== null;
  const past = usePast(first, long || kind === null ? null : foldHeight(kind));
  return { long: long || past, open, turn, first };
}
