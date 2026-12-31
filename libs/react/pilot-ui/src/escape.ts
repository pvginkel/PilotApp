/**
 * Esc (F110), which closes the top-most open thing of the page, one per press, in ui-conventions.md's order
 * ("Keys"). It is not heard in a text field, whose Esc is its own, nor with a modifier held. The library's
 * pieces and the page's own parts are in one order: a thing is in it while it is open (`useEscape`), and is
 * heard for from then on by itself. What is open in what is out of view (`InView`) is not Esc's while it is
 * (F160.5), but a dialog, which stands over the page whatever of it shows.
 */

import { createContext, useContext, useEffect, useRef, useSyncExternalStore } from 'react';

/**
 * Where the library's own pieces stand in Esc's order, bottom to top: Esc closes the open thing that stands
 * highest, and of those of one layer the one opened last. An act's question (ask.tsx) stands with the menus.
 * A page puts its own parts at the numbers between.
 */
export const LAYERS = { sheet: 100, popover: 200, menu: 300, dialog: 400 } as const;

const InViewContext = createContext(true);

/** Says of all that lies under it whether it is in view: a page may keep a screen drawn, out of sight. */
export const InView = InViewContext.Provider;

/** Whether what this lies in is in view; true where nothing says otherwise. */
export const useInView = (): boolean => useContext(InViewContext);

interface OpenThing {
  layer: number;
  opened: number;
  close: () => void;
  inView: () => boolean;
}

const openThings = new Set<OpenThing>();
let openings = 0;

const listeners = new Set<() => void>();
const onOpenThings = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};

/** Whether anything of the page's that Esc closes is open, in view or not. */
export const useAnythingOpen = (): boolean => useSyncExternalStore(onOpenThings, () => openThings.size > 0);

/** While `isOpen`, the thing is Esc's to close when it is the top-most of what is in view. */
export function useEscape(layer: number, isOpen: boolean, close: () => void): void {
  // A dialog is drawn in the page's body, outside what it was opened in, so it stays in sight while that is
  // out of it; and so does what a page has standing over one.
  const inView = useInView() || layer >= LAYERS.dialog;
  const closeRef = useRef(close);
  const inViewRef = useRef(inView);
  useEffect(() => {
    closeRef.current = close;
    inViewRef.current = inView;
  });
  useEffect(() => {
    if (!isOpen) return undefined;
    const thing = { layer, opened: ++openings, close: () => closeRef.current(), inView: () => inViewRef.current };
    if (openThings.size === 0) document.addEventListener('keydown', onKeyDown);
    openThings.add(thing);
    listeners.forEach((listener) => listener());
    return () => {
      openThings.delete(thing);
      if (openThings.size === 0) document.removeEventListener('keydown', onKeyDown);
      listeners.forEach((listener) => listener());
    };
  }, [layer, isOpen]);
}

function onKeyDown(event: KeyboardEvent): void {
  if (event.key !== 'Escape' || !isPageKey(event)) return;
  const top = topMost();
  if (!top) return;
  event.preventDefault();
  top.close();
}

function topMost(): OpenThing | undefined {
  let top: OpenThing | undefined;
  for (const thing of openThings) {
    if (!thing.inView()) continue;
    if (!top || thing.layer > top.layer || (thing.layer === top.layer && thing.opened > top.opened)) top = thing;
  }
  return top;
}

// The inputs that take no text: the keys on one are the page's, as on a button.
const TAKES_NO_TEXT: ReadonlySet<string> = new Set(['range', 'checkbox', 'radio', 'button', 'submit', 'reset', 'color', 'file', 'image', 'hidden']);

// By the types of the element's own page: each page has its own, and one in a frame is none of this page's.
function inTextField(target: EventTarget | null): boolean {
  const types = (target as Partial<Node> | null)?.ownerDocument?.defaultView;
  if (!types || !(target instanceof types.HTMLElement)) return false;
  if (target.isContentEditable) return true;
  const field = target.closest('input, textarea');
  return field instanceof types.HTMLTextAreaElement || (field instanceof types.HTMLInputElement && !TAKES_NO_TEXT.has(field.type));
}

/** Whether a key pressed is its page's, this one or one in a frame: outside a text field, and with no modifier held. */
export const isPageKey = (event: KeyboardEvent): boolean => !(event.ctrlKey || event.metaKey || event.altKey || inTextField(event.target));
