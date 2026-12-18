/**
 * The app's screens (F160.1, F175) and what of the address says which shows (F160.3, F175.2):
 * Projects, the app at its path with no hash; Chat, the app's path with `#chat/…` after it,
 * `#chat/new` a new chat, `#chat/<id>` a chat (F182.5), and `#chat/` alone none, which off a phone
 * opens the chat last open; and the dashboard, the app's path with `#dash/<tab>/<state>` after it,
 * the tab's id before the view's state. `#dash` alone names no tab: the dashboard as it was left, on
 * its first opening the new tab's panel.
 */

export type Screen = 'projects' | 'chat' | 'dashboard';

/** The dashboard's address after the app's path, naming no tab. */
export const DASH = '#dash';

/** Chat's addresses after the app's path, before what each names. */
const CHAT = '#chat/';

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
  return `${href.slice(0, href.length - hashOf(href).length)}${CHAT}${chatId}`;
}

/** A new chat's address at the app's path in `href`, `#chat/new`. */
export const newChatHref = (href: string): string => chatHref(href, NEW);
