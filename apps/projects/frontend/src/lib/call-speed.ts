/** Which of the page's calls tell how fast the connection is, by which the shell shows one that has gone slow (F149). */

/**
 * The analysis dashboard's routes, which the connection's speed is not told by: its reads run up to its
 * engine's timeout by design (F154.5), and its writes share their routes.
 */
const DASHBOARD = '/api/projects/ui/dashboard/';

/** Whether a request to the URL tells the connection's speed. */
export function tellsSpeed(url: string): boolean {
  return !new URL(url).pathname.startsWith(DASHBOARD);
}
