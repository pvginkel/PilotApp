/**
 * Measuring a box, and passing over one without a size. What is hidden with `display: none`, a part of a
 * page or the whole of it in a frame, is told as 0 by 0 and reads as 0 by 0. Taken for a size, that undoes
 * what was measured before: a chart is taken down, a scroll that was kept is lost. So nothing measures by a
 * `ResizeObserver` of its own, nor reads a box with nobody acting before it has asked whether there is one:
 *
 * - `SizeObserver` hears the sizes as they change.
 * - `hasSize()` and `onceSized()` are for a measure that is taken as something else comes: a scroll's event,
 *   a mutation, an answer, a draw.
 *
 * An element is without a size where both sides of its border box are 0. One with a width and no height has
 * a size, as a box has that nothing stands in yet.
 */

/** What of an element an observer watches, and by what it passes over it. */
interface Watched extends ResizeObserverOptions {
  /**
   * The box that the element is watched for, whose size then decides in place of the element's own. So a
   * line that is watched for the box it scrolls in is heard of as it goes, out of sight alone or out of the
   * page: the browser tells it as 0 by 0, and the box, whose content got shorter, has its size still.
   */
  judgedBy?: Element;
}

/**
 * A `ResizeObserver` that passes over an element without a size. What it hands on is the browser's own,
 * unchanged and in the browser's own moment: its first call too, and the one as the element is shown again,
 * also at the size it had before. Beside the entries it says whether an element among them was passed over
 * until then, `shown`: by its size alone, one that is shown again reads as one that was in sight all along.
 * It keeps hold of what it watches: Chromium's own observer does not, and tells nothing of an element
 * that left the page where that was collected as garbage before the browser drew.
 */
export class SizeObserver {
  readonly #observer: ResizeObserver;
  readonly #judges = new WeakMap<Element, Element | undefined>();
  readonly #passedOver = new WeakSet<Element>();
  readonly #watched = new Set<Element>();

  constructor(told: (entries: ResizeObserverEntry[], shown: boolean) => void) {
    this.#observer = new ResizeObserver((entries) => {
      let shown = false;
      const sized = entries.filter((entry) => {
        if (!this.#isSized(entry)) {
          this.#passedOver.add(entry.target);
          return false;
        }
        shown = this.#passedOver.delete(entry.target) || shown;
        return true;
      });
      if (sized.length > 0) told(sized, shown);
    });
  }

  #isSized({ target, borderBoxSize: [border] }: ResizeObserverEntry): boolean {
    const judge = this.#judges.get(target);
    return judge === undefined ? border.inlineSize !== 0 || border.blockSize !== 0 : hasSize(judge);
  }

  /** Watches the element, its content's box unless `box` names another. */
  observe(element: Element, { judgedBy, ...options }: Watched = {}): void {
    this.#judges.set(element, judgedBy);
    this.#watched.add(element);
    this.#observer.observe(element, options);
  }

  unobserve(element: Element): void {
    this.#observer.unobserve(element);
    this.#watched.delete(element);
  }

  /** Lets go of every element. It can watch others from then on. */
  disconnect(): void {
    this.#observer.disconnect();
    this.#watched.clear();
  }
}

/** Whether the element has a size, and so can be measured. */
export function hasSize(element: Element): boolean {
  const { width, height } = element.getBoundingClientRect();
  return width !== 0 || height !== 0;
}

/**
 * Calls `then` once the element has a size: at once where it has one, else as it is shown, before that is
 * painted, and one time alone. It answers what calls that off. The later call is an observer's: what gives a
 * watched element another size in it does so in the next frame, since the browser reports it as an error
 * otherwise. No observer hears the size of an inline element, so for one that has none the call never comes.
 */
export function onceSized(element: Element, then: () => void): () => void {
  if (hasSize(element)) {
    then();
    return () => {};
  }
  const shown = new SizeObserver(() => {
    shown.disconnect();
    then();
  });
  // Its content alone may stay without a size as the element gets one, of its border and its padding.
  shown.observe(element, { box: 'border-box' });
  return () => shown.disconnect();
}
