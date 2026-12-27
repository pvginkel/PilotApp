/**
 * Where a long text folds in the reader (F165.5; the mockup's `reader.js`, `LINES` and `foldable`): what no
 * agent said shows its first lines, how many by its kind, and the rest of it opens. Text as written is parted
 * at a line's end, so that what is past the fold is no part of the page's layout until it opens; a message is
 * Markdown, which no line's end parts, and is cut off at the fold's height alone. A text of few lines that
 * wrap past that height folds there as well, which the page measures. Pure, with no DOM.
 */

/** A text that folds: a tool's result, a call's thinking, an entry of the harness's, or a message. */
export type FoldKind = 'result' | 'thinking' | 'entry' | 'message';

/** The lines a folded text shows, and the height of one, in pixels, which it is drawn at. */
export const FOLDS: Readonly<Record<FoldKind, { lines: number; height: number }>> = {
  result: { lines: 6, height: 18 },
  thinking: { lines: 3, height: 21 },
  entry: { lines: 3, height: 18 },
  message: { lines: 8, height: 24 },
};

/** The height a text of `kind` folds at, in pixels. */
export const foldHeight = (kind: FoldKind): number => FOLDS[kind].lines * FOLDS[kind].height;

/** The first lines of `text`, as many as its kind shows, and what is past them; none where it has no more. */
export function parted(text: string, kind: Exclude<FoldKind, 'message'>): [first: string, rest: string | null] {
  let end = -1;
  for (let line = 0; line < FOLDS[kind].lines; line++) {
    end = text.indexOf('\n', end + 1);
    if (end < 0) return [text, null];
  }
  return [text.slice(0, end), text.slice(end + 1)];
}

/** The lines of `text`. */
export function linesOf(text: string): number {
  let lines = 1;
  for (let at = text.indexOf('\n'); at >= 0; at = text.indexOf('\n', at + 1)) lines++;
  return lines;
}
