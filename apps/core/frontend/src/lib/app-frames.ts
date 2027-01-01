/**
 * The apps' pages in their frames, as this page looks into them, which are all of its own origin: for the keys that an
 * app leaves (keys.ts), for what is being typed, for what a reload would take (text-fields.ts, reload-hold.ts), and for
 * whether a page is there at all (app-frame.tsx). It only listens and looks. It calls nothing of an app's page and changes
 * nothing in it.
 */

/** The app's frame that can be seen, by its looks (app-frame.tsx); none while the page's own screen shows. */
export const shownFrame = (): HTMLIFrameElement | null => document.querySelector('.app-frame:not(.opening, .away)');

/** The page in a frame; none where the browser has one of its own there, as where no server was reached. */
export const pageIn = (frame: HTMLIFrameElement | null): Document | null => frame?.contentDocument ?? null;

/** Whether a page has come into the frame, its files yet to follow or not: the browser has an empty one there before. */
export const hasCome = (frame: HTMLIFrameElement | null): boolean => (pageIn(frame)?.URL ?? 'about:blank') !== 'about:blank';

/** This page and each app's, those out of view too. */
export const allPages = (): Document[] => [document, ...[...document.querySelectorAll<HTMLIFrameElement>('.app-frame')].map(pageIn).filter((page) => page !== null)];
