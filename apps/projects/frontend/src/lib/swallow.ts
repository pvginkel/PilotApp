/**
 * The `type` event a release fires after its drag, its click or its menu, reaches nothing: the drag
 * had the release. The browser fires it with the release or not at all, so that only the first is
 * held, and none that comes later.
 */
export function swallow(type: 'click' | 'contextmenu'): void {
  const stop = () => window.removeEventListener(type, eat, true);
  const eat = (event: Event) => {
    event.stopPropagation();
    event.preventDefault();
    stop();
  };
  window.addEventListener(type, eat, true);
  setTimeout(stop, 0);
}
