/**
 * When the page looks whether something is due by the date, as the renewal of its sign-in: at each beat, and at
 * once as it wakes. It never waits for the moment itself by a timer. One stands while the device sleeps, and a
 * browser runs those of a page out of sight once a minute, or not at all, as on a phone.
 */

/** How often the page looks, in milliseconds, where the browser lets it. */
const BEAT_MS = 5000;

/** What a browser may tell as a page wakes: it is in sight, runs again, is shown anew, has the focus or the network. */
const WAKES: [EventTarget, string][] = [
  [document, 'visibilitychange'],
  [document, 'resume'],
  [window, 'pageshow'],
  [window, 'focus'],
  [window, 'online'],
];

/**
 * Has `look` do what is due by a date, in milliseconds, for as long as the page is open: this moment as the page
 * wakes, and at a beat as far ahead as the last one took, which the next can take too.
 */
export function whileOpen(look: (date: number) => void): void {
  // eslint-disable-next-line no-restricted-properties -- The date, which goes on while the page doesn't.
  const now = () => Date.now();
  let last = now();
  setInterval(() => {
    const beat = now();
    look(beat + Math.max(beat - last, BEAT_MS));
    last = beat;
  }, BEAT_MS);
  for (const [told, wake] of WAKES) told.addEventListener(wake, () => look(now()));
}
