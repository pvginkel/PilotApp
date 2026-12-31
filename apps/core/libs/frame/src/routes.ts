/**
 * An app's two routes: the one of its own page, which its frame has, and the one in the address bar, which its
 * router has and which the page server answers with the shell.
 */

export interface AppRoutes {
  /** What each address of the app's begins with, as `/harbour`. */
  address: string;
  /** Where its own page is, as `/ui/harbour`. */
  page: string;
}

/** Whether an address, whatever stands behind its path, is `route` or under it. */
export const isUnder = (route: string, href: string): boolean => href.startsWith(route) && /^(?:$|[/?#])/.test(href.slice(route.length));

/** The same place under another route. A route alone is itself, and the page's has a slash behind it. */
function under(from: string, to: string, href: string): string {
  const rest = href.slice(from.length);
  return to + (/^\/(?=$|[?#])/.test(rest) ? rest.slice(1) : rest);
}

/** The first address of a frame's page, for the app's address `href`, with its query and what is behind the `#` as they are. */
export function pageAt({ address, page }: AppRoutes, href: string): string {
  const rest = under(address, '', href);
  return `${page}${rest.startsWith('/') ? '' : '/'}${rest}`;
}

/** The app's address that its own page was opened at `href` for. */
export const addressAt = ({ address, page }: AppRoutes, href: string): string => under(page, address, href);
