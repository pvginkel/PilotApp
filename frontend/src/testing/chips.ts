/** A chip's words in its pill (shared.css). */

/**
 * How far a chip's words, its text and not its icon, stand above its pill's middle, and the pill's
 * height. Its words are the text it draws, in the chip itself or in its label; text it draws none
 * of, one hidden, is left out.
 */
export function lift(chip: Element): { lift: number; height: number } {
  const walker = document.createTreeWalker(chip, NodeFilter.SHOW_TEXT);
  const texts: Node[] = [];
  while (walker.nextNode()) {
    const drawn = document.createRange();
    drawn.selectNodeContents(walker.currentNode);
    if (drawn.getClientRects().length > 0) texts.push(walker.currentNode);
  }
  const words = document.createRange();
  words.setStartBefore(texts[0]);
  words.setEndAfter(texts[texts.length - 1]);
  const [text, pill] = [words.getBoundingClientRect(), chip.getBoundingClientRect()];
  return { lift: (pill.top + pill.bottom) / 2 - (text.top + text.bottom) / 2, height: pill.height };
}
