/**
 * The app's screens (F160.1, F175) and what of an address says which shows (F160.3, F175.2). Each has two forms, and
 * `app-history.ts` turns the one into the other and back.
 *
 * Inside the app every address is the app's path, the Projects screen's, and what shows over that is a hash after it, so
 * that the router never takes the Projects screen down: none for Projects; for Chat `#chat/…`, `#chat/new` a new chat,
 * `#chat/<id>` a chat (F182.5), and `#chat/` alone none, which off a phone opens the chat last open; and for the
 * dashboard `#dash/<tab>/<state>`, the tab's id before the view's state. `#dash` alone names no tab: the dashboard as it
 * was left, on its first opening the new tab's panel. These are the addresses that Pilot's links had once, so that they
 * are read wherever one comes from outside too.
 *
 * In the address bar each screen has a path of its own: Projects `/projects` and what is under it, Chat `/projects/chat`
 * and `/projects/chat/<id>`, and the dashboard `/projects/dashboard#<tab>/<state>`.
 */

export type Screen = 'projects' | 'chat' | 'dashboard';

/** The dashboard's address after the app's path, naming no tab. */
export const DASH = '#dash';

/** Chat's addresses after the app's path, before what each names. */
export const CHAT = '#chat/';

/** Where each screen is in the address bar, Projects at its home. */
export const IN_BAR: Record<Screen, string> = { projects: '/projects', chat: '/projects/chat', dashboard: '/projects/dashboard' };

/** What after Chat's addresses names a new chat. */
const NEW = 'new';

/** The hash of an href as the browser holds it, its `#` first; empty where it has none. */
export function hashOf(href: string): string {
  const at = href.indexOf('#');
  return at < 0 ? '' : href.slice(at);
}

/** The screen a hash names, `#` first: the dashboard's `#dash` and every address under `#dash/`, Chat's under `#chat/`, else Projects. */
export function screenOf(hash: string): Screen {
  if (hash === DASH || hash.startsWith(`${DASH}/`)) return 'dashboard';
  return hash.startsWith(CHAT) ? 'chat' : 'projects';
}

/** The screen that a path of the address bar is of: all under Chat's and under the dashboard's is theirs, and names no project. */
export function screenInBar(path: string): Screen {
  const named = (['chat', 'dashboard'] as const).find((screen) => path === IN_BAR[screen] || path.startsWith(`${IN_BAR[screen]}/`));
  return named ?? 'projects';
}

/** The app's path in an address of its own, without its hash: the Projects screen's, behind whatever shows over it. */
export const pathBehind = (href: string): string => href.slice(0, href.length - hashOf(href).length);

/** The chat a Chat address names, by its id; null for a new chat's and for `#chat/` alone. */
export function chatNamed(hash: string): string | null {
  const named = hash.slice(CHAT.length);
  return named === '' || named === NEW ? null : named;
}

/** Whether a hash is Chat's address naming nothing, `#chat/` alone. */
export const namesNoChat = (hash: string): boolean => hash === CHAT;

/** Chat's address naming nothing, `#chat/`, at the app's path in `href`: where Chat's tab enters. */
export const chatScreenHref = (href: string): string => chatHref(href, '');

/** The address of the chat `chatId` at the app's path in `href`. */
export function chatHref(href: string, chatId: string): string {
  return `${pathBehind(href)}${CHAT}${chatId}`;
}

/** A new chat's address at the app's path in `href`, `#chat/new`. */
export const newChatHref = (href: string): string => chatHref(href, NEW);
