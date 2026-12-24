/** Prose as the browser draws it: the sizes of the type scale, and a heading's own size and room. */

/** A size of the type scale as the page has it, in pixels: `--text-lg`. */
export const scaleOf = (name: string): number => parseFloat(getComputedStyle(document.documentElement).getPropertyValue(name));

/** A heading's size, its weight, the space it keeps above it, and how far it stands under what comes before it in its text. */
export function headingOf(heading: Element) {
  const { fontSize, fontWeight, marginTop } = getComputedStyle(heading);
  const before = heading.previousElementSibling;
  return {
    size: parseFloat(fontSize),
    weight: fontWeight,
    above: parseFloat(marginTop),
    /** Whether it is the first thing in its text. */
    opens: before === null,
    gap: before === null ? null : heading.getBoundingClientRect().top - before.getBoundingClientRect().bottom,
  };
}
